/* global window, document, fetch, TextDecoder, AbortController */
(function () {
  "use strict";

  var CONFIG = window.APP_CONFIG || {};
  var DATA = window.KG_DATA;
  var ENGINE = window.KGEngine;

  var els = {
    messages: document.getElementById("messages"),
    form: document.getElementById("chat-form"),
    input: document.getElementById("question-input"),
    send: document.getElementById("send-button"),
    clear: document.getElementById("clear-button"),
    statusPill: document.getElementById("status-pill"),
    statusText: document.getElementById("status-text"),
    charCount: document.getElementById("char-count"),
    evidence: document.getElementById("evidence"),
    evidenceCount: document.getElementById("evidence-count"),
    contextBox: document.getElementById("context-box"),
    contextText: document.getElementById("context-text"),
    statEntities: document.getElementById("stat-entities"),
    statInstances: document.getElementById("stat-instances"),
    statProperties: document.getElementById("stat-properties"),
    statRelations: document.getElementById("stat-relations"),
    dataBanner: document.getElementById("data-banner"),
  };

  var welcomeHTML = els.messages.innerHTML;
  var prepared = null;
  var state = {
    busy: false,
    lastSources: null,
  };
  var API_URL = String(CONFIG.baseUrl || "https://api.deepseek.com").replace(/\/+$/, "") + "/chat/completions";

  /* ------------------------------------------------------------------------
     基础渲染
     ------------------------------------------------------------------------ */
  function escapeHtml(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function renderInline(text) {
    return text
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/__(.+?)__/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  }

  function renderMarkdown(raw) {
    var text = escapeHtml(raw || "").replace(/\r\n/g, "\n");
    var lines = text.split("\n");
    var out = [];
    var listType = null;

    function closeList() {
      if (listType) {
        out.push("</" + listType + ">");
        listType = null;
      }
    }

    lines.forEach(function (original) {
      var line = original.trim();
      if (!line) {
        closeList();
        return;
      }

      var heading = line.match(/^#{1,4}\s+(.+)$/);
      if (heading) {
        closeList();
        out.push("<h3>" + renderInline(heading[1]) + "</h3>");
        return;
      }

      var bullet = line.match(/^[-*•]\s+(.+)$/);
      if (bullet) {
        if (listType !== "ul") {
          closeList();
          out.push("<ul>");
          listType = "ul";
        }
        out.push("<li>" + renderInline(bullet[1]) + "</li>");
        return;
      }

      var numbered = line.match(/^\d+[.、)]\s+(.+)$/);
      if (numbered) {
        if (listType !== "ol") {
          closeList();
          out.push("<ol>");
          listType = "ol";
        }
        out.push("<li>" + renderInline(numbered[1]) + "</li>");
        return;
      }

      closeList();
      out.push("<p>" + renderInline(line) + "</p>");
    });
    closeList();
    return out.join("");
  }

  function nowLabel() {
    return new Date().toLocaleTimeString("zh-CN", {
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function scrollToBottom() {
    window.requestAnimationFrame(function () {
      els.messages.scrollTop = els.messages.scrollHeight;
    });
  }

  function addMessage(role, content, options) {
    options = options || {};
    var article = document.createElement("article");
    article.className = "message " + role;
    if (options.error) {
      article.classList.add("error");
    }

    var avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = role === "user" ? "YOU" : "KG";

    var main = document.createElement("div");
    main.className = "message-main";

    var meta = document.createElement("div");
    meta.className = "message-meta";
    meta.textContent = options.loading
      ? "正在检索本地图谱"
      : role === "user"
        ? "你 · " + nowLabel()
        : "知识图谱助手 · " + nowLabel();

    var body = document.createElement("div");
    body.className = "message-content";

    if (options.loading) {
      body.innerHTML = '<span class="loading-dots"><span></span><span></span><span></span></span>';
    } else if (role === "assistant") {
      body.innerHTML = renderMarkdown(content);
    } else {
      body.textContent = content;
      body.style.whiteSpace = "pre-wrap";
    }

    var foot = document.createElement("div");
    foot.className = "message-foot";

    main.appendChild(meta);
    main.appendChild(body);
    main.appendChild(foot);
    article.appendChild(avatar);
    article.appendChild(main);
    els.messages.appendChild(article);
    scrollToBottom();

    return { article: article, meta: meta, body: body, foot: foot };
  }

  function appendSourceChips(foot, sources) {
    if (!sources || !sources.instances || !sources.instances.length) {
      return;
    }
    var seen = Object.create(null);
    sources.instances.slice(0, 5).forEach(function (item) {
      var name = item.name || "";
      if (!name || seen[name]) {
        return;
      }
      seen[name] = true;
      var chip = document.createElement("span");
      chip.className = "source-chip";
      chip.innerHTML = "<b>证据</b>";
      chip.appendChild(document.createTextNode(name));
      foot.appendChild(chip);
    });
  }

  /* ------------------------------------------------------------------------
     证据面板
     ------------------------------------------------------------------------ */
  function makeGroup(title, count) {
    var group = document.createElement("section");
    group.className = "evidence-group";
    var header = document.createElement("div");
    header.className = "evidence-group-title";
    var left = document.createElement("span");
    left.textContent = title;
    var right = document.createElement("span");
    right.textContent = String(count);
    header.append(left, right);
    group.appendChild(header);
    return group;
  }

  function addCard(group) {
    var card = document.createElement("div");
    card.className = "evidence-card";
    group.appendChild(card);
    return card;
  }

  function renderEvidence(sources, stats) {
    sources = sources || {};
    var instances = sources.instances || [];
    var entities = sources.entities || [];
    var properties = sources.properties || [];
    var relations = sources.relations || [];
    var total = instances.length + entities.length;

    els.evidenceCount.textContent = String(total);
    els.evidence.innerHTML = "";

    if (!instances.length && !entities.length && !properties.length && !relations.length) {
      var empty = document.createElement("div");
      empty.className = "evidence-empty";
      empty.innerHTML =
        '<div class="empty-graphic" aria-hidden="true"><span></span><span></span><span></span><span></span></div>' +
        "<p>没有检索到足够相关的图谱证据。可以换一个更具体的实例名或类别名。</p>";
      els.evidence.appendChild(empty);
      els.contextText.textContent = "暂无";
      return;
    }

    if (instances.length) {
      var instanceGroup = makeGroup("命中实例", instances.length);
      instances.forEach(function (item) {
        var card = addCard(instanceGroup);
        var name = document.createElement("div");
        name.className = "evidence-name";
        name.textContent = item.name || "";
        var sub = document.createElement("div");
        sub.className = "evidence-sub";
        sub.textContent = "类别：" + (item.entity || "未知") + " · 属性 " + (item.property_count || 0) + " 条";
        card.append(name, sub);
      });
      els.evidence.appendChild(instanceGroup);
    }

    if (entities.length) {
      var entityGroup = makeGroup("相关类别", entities.length);
      var chips = document.createElement("div");
      chips.className = "entity-chips";
      entities.forEach(function (item) {
        var chip = document.createElement("span");
        chip.className = "entity-chip";
        chip.textContent = item.name || "";
        chips.appendChild(chip);
      });
      entityGroup.appendChild(chips);
      els.evidence.appendChild(entityGroup);
    }

    if (properties.length) {
      var propGroup = makeGroup("属性证据", properties.length);
      var propCard = addCard(propGroup);
      properties.slice(0, 12).forEach(function (item) {
        var row = document.createElement("div");
        row.className = "property-row";
        var key = document.createElement("span");
        key.className = "property-key";
        key.textContent = item.key || "";
        var value = document.createElement("span");
        value.className = "property-value";
        value.textContent = item.value || "";
        row.append(key, value);
        propCard.appendChild(row);
      });
      if (properties.length > 12) {
        var propMore = document.createElement("div");
        propMore.className = "evidence-sub";
        propMore.textContent = "还有 " + (properties.length - 12) + " 条属性未展示";
        propCard.appendChild(propMore);
      }
      els.evidence.appendChild(propGroup);
    }

    if (relations.length) {
      var relGroup = makeGroup("关系证据", relations.length);
      var relCard = addCard(relGroup);
      relations.slice(0, 10).forEach(function (item) {
        var row = document.createElement("div");
        row.className = "relation-row";
        var source = document.createElement("span");
        source.className = "relation-node";
        source.textContent = item.source || "";
        var type = document.createElement("span");
        type.className = "relation-type";
        type.textContent = item.relation || "";
        var target = document.createElement("span");
        target.className = "relation-node";
        target.textContent = item.target || "";
        row.append(source, type, target);
        relCard.appendChild(row);
      });
      if (relations.length > 10) {
        var relMore = document.createElement("div");
        relMore.className = "evidence-sub";
        relMore.textContent = "还有 " + (relations.length - 10) + " 条关系未展示";
        relCard.appendChild(relMore);
      }
      els.evidence.appendChild(relGroup);
    }

    if (stats && stats.context_chars) {
      var note = document.createElement("div");
      note.className = "evidence-sub";
      note.style.padding = "2px 2px 5px";
      note.textContent = "送入模型上下文 " + stats.context_chars + " 字符 · 实例 " + (stats.instances || 0) + " 个";
      els.evidence.appendChild(note);
    }
  }

  function setContext(context) {
    els.contextText.textContent = context || "暂无";
  }

  /* ------------------------------------------------------------------------
     SSE
     ------------------------------------------------------------------------ */
  function parseSSEBlock(block) {
    var event = "message";
    var dataLines = [];
    block.split("\n").forEach(function (line) {
      if (line.indexOf("event:") === 0) {
        event = line.slice(6).trim();
      } else if (line.indexOf("data:") === 0) {
        dataLines.push(line.slice(5).trim());
      }
    });
    if (!dataLines.length) {
      return null;
    }
    try {
      return { event: event, data: JSON.parse(dataLines.join("\n")) };
    } catch (error) {
      return null;
    }
  }

  async function readSSE(response, onEvent) {
    if (!response.body) {
      throw new Error("当前浏览器不支持流式响应，请使用新版 Edge 或 Chrome");
    }
    var reader = response.body.getReader();
    var decoder = new TextDecoder("utf-8");
    var buffer = "";

    while (true) {
      var result = await reader.read();
      if (result.done) {
        break;
      }
      buffer = (buffer + decoder.decode(result.value, { stream: true })).replace(/\r\n/g, "\n");
      var index = buffer.indexOf("\n\n");
      while (index >= 0) {
        var block = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        var parsed = parseSSEBlock(block);
        if (parsed) {
          await onEvent(parsed.event, parsed.data);
        }
        index = buffer.indexOf("\n\n");
      }
    }
    if (buffer.trim()) {
      var tail = parseSSEBlock(buffer);
      if (tail) {
        await onEvent(tail.event, tail.data);
      }
    }
  }

  /* ------------------------------------------------------------------------
     问答
     ------------------------------------------------------------------------ */
  function setBusy(busy) {
    state.busy = busy;
    els.send.disabled = busy;
    els.input.disabled = busy;
  }

  function hideWelcome() {
    var welcome = els.messages.querySelector(".welcome-card");
    if (welcome) {
      welcome.remove();
    }
  }

  function friendlyError(error) {
    var message = error && error.message ? error.message : "请求失败，请稍后再试";
    if (/Failed to fetch|NetworkError|Load failed/i.test(message)) {
      return "无法连接 DeepSeek。请检查网络，或确认浏览器允许本地 HTML 访问 https://api.deepseek.com";
    }
    return message;
  }

  async function streamDeepSeek(messages, onDelta) {
    var apiKey = String(CONFIG.apiKey || "").trim();
    if (!apiKey) {
      throw new Error("缺少 DeepSeek API Key，请编辑 config.js 中的 apiKey");
    }

    var response;
    try {
      response = await fetch(API_URL, {
        method: "POST",
        headers: {
          Authorization: "Bearer " + apiKey,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          model: CONFIG.model || "deepseek-chat",
          messages: messages,
          temperature: typeof CONFIG.temperature === "number" ? CONFIG.temperature : 0.2,
          max_tokens: CONFIG.maxTokens || 1400,
          stream: true,
        }),
      });
    } catch (error) {
      throw new Error(friendlyError(error));
    }

    if (!response.ok) {
      var detail = "";
      try {
        var payload = await response.json();
        detail = (payload.error && payload.error.message) || payload.message || "";
      } catch (error) {
        detail = (await response.text()).slice(0, 200);
      }
      if (response.status === 401) {
        throw new Error("DeepSeek API Key 无效或已过期，请更新 config.js");
      }
      if (response.status === 402) {
        throw new Error("DeepSeek 账户余额不足，请充值后再试");
      }
      if (response.status === 429) {
        throw new Error("DeepSeek 请求过于频繁，请稍后再试");
      }
      throw new Error("DeepSeek 请求失败（HTTP " + response.status + "）：" + (detail || "未知错误"));
    }

    await readSSE(response, function (event, data) {
      // 兼容两种 SSE：服务端封装的 event: delta，以及 DeepSeek 原生的 data-only chunk。
      if (event === "delta" && data && data.content) {
        onDelta(data.content);
        return;
      }
      if (event === "message" && data && data.choices) {
        var choice = data.choices[0] || {};
        var delta = choice.delta || {};
        if (delta.content) {
          onDelta(delta.content);
        }
      }
    });
  }

  async function sendQuestion(rawQuestion) {
    var question = String(rawQuestion || "").trim();
    if (!question || state.busy) {
      return;
    }
    if (!prepared) {
      addMessage("assistant", "本地图谱数据没有加载成功，请检查 graph-data.js 是否存在。", { error: true });
      return;
    }

    hideWelcome();
    addMessage("user", question);
    var assistant = addMessage("assistant", "", { loading: true });
    setBusy(true);
    els.input.value = "";
    updateComposer();
    setContext("");
    state.lastSources = null;

    var streamedText = "";
    var gotMeta = false;
    var gotContent = false;
    var streamError = null;
    var renderQueued = false;

    function scheduleRender() {
      if (renderQueued) {
        return;
      }
      renderQueued = true;
      window.requestAnimationFrame(function () {
        renderQueued = false;
        assistant.body.innerHTML = renderMarkdown(streamedText || " ");
        scrollToBottom();
      });
    }

    try {
      // 让“正在检索”状态先渲染出来
      await new Promise(function (resolve) { window.setTimeout(resolve, 20); });

      var result = ENGINE.retrieve(question, prepared);
      gotMeta = true;
      state.lastSources = result.sources;
      renderEvidence(result.sources, result.stats);
      setContext(result.context);

      if (!result.context) {
        assistant.meta.textContent = "本地知识图谱检索完成";
        assistant.body.innerHTML = renderMarkdown(ENGINE.NO_CONTEXT_ANSWER);
        appendSourceChips(assistant.foot, result.sources);
        return;
      }

      assistant.meta.textContent = "DeepSeek 正在生成";
      var messages = ENGINE.buildMessages(question, result.context);

      await streamDeepSeek(messages, function (chunk) {
        gotContent = true;
        streamedText += chunk;
        scheduleRender();
      });

      if (streamError) {
        throw streamError;
      }
      if (!streamedText.trim()) {
        streamedText = "模型没有返回内容，请换一种问法再试。";
      }

      assistant.meta.textContent = "知识图谱助手 · " + nowLabel();
      assistant.body.innerHTML = renderMarkdown(streamedText);
      appendSourceChips(assistant.foot, state.lastSources);
      scrollToBottom();
    } catch (error) {
      var message = friendlyError(error);
      assistant.article.classList.add("error");
      assistant.meta.textContent = streamedText ? "回答中断" : "请求失败";
      assistant.body.innerHTML = renderMarkdown(
        (streamedText ? streamedText + "\n\n" : "") + "**错误：** " + message
      );
    } finally {
      setBusy(false);
      if (gotMeta && !gotContent) {
        // 没有调用模型（无检索结果）时也保持本地状态提示
        setStatus("本地图谱已就绪", "ok");
      }
      scrollToBottom();
    }
  }

  /* ------------------------------------------------------------------------
     状态和输入
     ------------------------------------------------------------------------ */
  function setStatus(text, kind, title) {
    els.statusPill.classList.remove("ok", "error");
    if (kind) {
      els.statusPill.classList.add(kind);
    }
    els.statusText.textContent = text;
    if (title) {
      els.statusPill.title = title;
    }
  }

  function initStatus() {
    if (!DATA || !prepared) {
      setStatus("图谱数据缺失", "error", "请确认 graph-data.js 与 HTML 在同一文件夹");
      return;
    }
    var meta = DATA.meta || {};
    els.statEntities.textContent = String(meta.entities || 0);
    els.statInstances.textContent = String(meta.instances || 0);
    els.statProperties.textContent = String(meta.properties || 0);
    els.statRelations.textContent = String(meta.relations || 0);
    if (els.dataBanner) {
      els.dataBanner.innerHTML =
        "<b>本地文件模式</b> · " + (meta.instances || 0) + " 个实例、" +
        (meta.properties || 0) + " 条属性、" + (meta.relations || 0) + " 条业务关系已随页面加载";
    }

    var hasKey = Boolean(String(CONFIG.apiKey || "").trim());
    if (!hasKey) {
      setStatus("缺少 API Key", "error", "请编辑 config.js 中的 apiKey");
      return;
    }
    setStatus(
      "本地图谱已就绪",
      "ok",
      "模型：" + (CONFIG.model || "deepseek-chat") + " · 数据：" + (meta.instances || 0) + " 个实例"
    );
  }

  function updateComposer() {
    var length = els.input.value.length;
    els.charCount.textContent = length + " / 500";
    els.charCount.classList.toggle("near-limit", length > 450);
    els.input.style.height = "auto";
    els.input.style.height = Math.min(els.input.scrollHeight, 150) + "px";
  }

  function bindSuggestions() {
    var container = document.getElementById("suggestions");
    if (!container) {
      return;
    }
    container.querySelectorAll("[data-question]").forEach(function (button) {
      button.addEventListener("click", function () {
        var question = button.getAttribute("data-question") || button.textContent;
        sendQuestion(question);
      });
    });
  }

  /* ------------------------------------------------------------------------
     启动
     ------------------------------------------------------------------------ */
  try {
    if (!ENGINE) {
      throw new Error("engine.js 未加载");
    }
    if (!DATA) {
      throw new Error("graph-data.js 未加载");
    }
    prepared = ENGINE.prepare(DATA);
  } catch (error) {
    console.error(error);
    prepared = null;
  }

  els.form.addEventListener("submit", function (event) {
    event.preventDefault();
    sendQuestion(els.input.value);
  });

  els.input.addEventListener("input", updateComposer);

  els.input.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      sendQuestion(els.input.value);
    }
  });

  els.clear.addEventListener("click", function () {
    if (state.busy) {
      return;
    }
    els.messages.innerHTML = welcomeHTML;
    els.evidence.innerHTML =
      '<div class="evidence-empty"><div class="empty-graphic" aria-hidden="true"><span></span><span></span><span></span><span></span></div><p>提问后，这里会显示从本地图谱命中的实例、属性和关系。</p></div>';
    els.evidenceCount.textContent = "0";
    els.contextText.textContent = "暂无";
    els.contextBox.open = false;
    state.lastSources = null;
    els.input.focus();
    bindSuggestions();
    initStatus();
  });

  initStatus();
  bindSuggestions();
  updateComposer();
})();
