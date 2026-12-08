/* global window, document, fetch, TextDecoder */
(function () {
  "use strict";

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
  var state = {
    busy: false,
    lastMeta: null,
  };

  /* ------------------------------------------------------------------
     安全 Markdown 渲染
     ------------------------------------------------------------------ */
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
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, function (_match, label, url) {
        return '<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + label + "</a>";
      })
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
      ? "正在检索图谱与网络"
      : role === "user"
        ? "你 · " + nowLabel()
        : "综合问答助手 · " + nowLabel();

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

  function safeUrl(url) {
    try {
      var parsed = new URL(url);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        return parsed.href;
      }
    } catch (error) {
      /* invalid url */
    }
    return "#";
  }

  function domainOf(url) {
    try {
      return new URL(url).hostname.replace(/^www\./, "");
    } catch (error) {
      return url;
    }
  }

  function appendSourceChips(foot, meta) {
    if (!meta) {
      return;
    }
    var seen = Object.create(null);
    var kgInstances = (meta.sources && meta.sources.kg && meta.sources.kg.instances) || [];
    kgInstances.slice(0, 4).forEach(function (item) {
      if (!item.name || seen[item.name]) {
        return;
      }
      seen[item.name] = true;
      var chip = document.createElement("span");
      chip.className = "source-chip";
      chip.innerHTML = "<b>图谱</b>";
      chip.appendChild(document.createTextNode(item.name));
      foot.appendChild(chip);
    });

    var vector = (meta.sources && meta.sources.vector) || [];
    vector.slice(0, 2).forEach(function (item) {
      var name = item.name || "";
      if (!name || seen[name]) {
        return;
      }
      seen[name] = true;
      var chip = document.createElement("span");
      chip.className = "source-chip";
      chip.innerHTML = "<b>向量</b>";
      chip.appendChild(document.createTextNode(name));
      foot.appendChild(chip);
    });

    var web = (meta.sources && meta.sources.web) || [];
    web.slice(0, 2).forEach(function (item) {
      var domain = domainOf(item.url || "");
      if (!domain || seen[domain]) {
        return;
      }
      seen[domain] = true;
      var chip = document.createElement("span");
      chip.className = "source-chip";
      chip.innerHTML = "<b>网络</b>";
      chip.appendChild(document.createTextNode(domain));
      foot.appendChild(chip);
    });
  }

  /* ------------------------------------------------------------------
     证据面板
     ------------------------------------------------------------------ */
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

  function renderEvidence(meta) {
    var sources = (meta && meta.sources) || {};
    var kg = sources.kg || {};
    var instances = kg.instances || [];
    var entities = kg.entities || [];
    var properties = kg.properties || [];
    var relations = kg.relations || [];
    var vector = sources.vector || [];
    var vectorError = sources.vector_error || "";
    var vectorNote = sources.vector_note || "";
    var web = sources.web || [];
    var webError = sources.web_error || "";
    var stats = (meta && meta.stats) || {};

    els.evidenceCount.textContent = String(instances.length + vector.length + web.length);
    els.evidence.innerHTML = "";

    if (!instances.length && !vector.length && !web.length && !webError && !vectorError) {
      var empty = document.createElement("div");
      empty.className = "evidence-empty";
      empty.innerHTML =
        '<div class="empty-graphic" aria-hidden="true"><span></span><span></span><span></span><span></span></div>' +
        "<p>没有检索到足够相关的图谱、向量或网络证据。</p>";
      els.evidence.appendChild(empty);
      return;
    }

    if (vectorError) {
      var vectorWarnGroup = makeGroup("向量检索状态", 1);
      var vectorWarn = document.createElement("div");
      vectorWarn.className = "warning-card";
      vectorWarn.textContent = vectorError;
      vectorWarnGroup.appendChild(vectorWarn);
      els.evidence.appendChild(vectorWarnGroup);
    } else if (vectorNote && sources.vector_backend !== "bge_m3") {
      var vectorNoteGroup = makeGroup("向量检索状态", 1);
      var vectorNoteCard = document.createElement("div");
      vectorNoteCard.className = "warning-card vector-note";
      vectorNoteCard.textContent = vectorNote;
      vectorNoteGroup.appendChild(vectorNoteCard);
      els.evidence.appendChild(vectorNoteGroup);
    }

    if (webError) {
      var warningGroup = makeGroup("网络检索状态", 1);
      var warning = document.createElement("div");
      warning.className = "warning-card";
      warning.textContent = webError;
      warningGroup.appendChild(warning);
      if (sources.web_query) {
        var query = document.createElement("div");
        query.className = "web-query";
        query.textContent = "网络检索词：" + sources.web_query;
        warningGroup.appendChild(query);
      }
      els.evidence.appendChild(warningGroup);
    }

    if (instances.length) {
      var group = makeGroup("图谱实例", instances.length);
      instances.forEach(function (item) {
        var card = addCard(group);
        var name = document.createElement("div");
        name.className = "evidence-name";
        name.textContent = item.name || "";
        var sub = document.createElement("div");
        sub.className = "evidence-sub";
        sub.textContent = "类别：" + (item.entity || "未知") + " · 属性 " + (item.property_count || 0) + " 条";
        card.append(name, sub);
      });
      els.evidence.appendChild(group);
    }

    if (entities.length) {
      var entityGroup = makeGroup("图谱类别", entities.length);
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
      var propGroup = makeGroup("图谱属性", properties.length);
      var propCard = addCard(propGroup);
      properties.slice(0, 10).forEach(function (item) {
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
      if (properties.length > 10) {
        var more = document.createElement("div");
        more.className = "evidence-sub";
        more.textContent = "还有 " + (properties.length - 10) + " 条属性未展示";
        propCard.appendChild(more);
      }
      els.evidence.appendChild(propGroup);
    }

    if (relations.length) {
      var relGroup = makeGroup("图谱关系", relations.length);
      var relCard = addCard(relGroup);
      relations.slice(0, 8).forEach(function (item) {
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
      if (relations.length > 8) {
        var relMore = document.createElement("div");
        relMore.className = "evidence-sub";
        relMore.textContent = "还有 " + (relations.length - 8) + " 条关系未展示";
        relCard.appendChild(relMore);
      }
      els.evidence.appendChild(relGroup);
    }

    if (vector.length) {
      var vectorTitle = sources.vector_backend === "bge_m3" ? "BGE-M3 向量证据" : "向量证据（TF-IDF 回退）";
      var vectorGroup = makeGroup(vectorTitle, vector.length);
      vector.forEach(function (item) {
        var card = addCard(vectorGroup);
        var name = document.createElement("div");
        name.className = "evidence-name";
        name.textContent = (item.name || "") + (item.entity ? "（" + item.entity + "）" : "");

        var scoreValue = item.rerank_score;
        if (scoreValue === null || scoreValue === undefined) {
          scoreValue = item.vector_score;
        }
        var sub = document.createElement("div");
        sub.className = "evidence-sub";
        sub.textContent = "语义分 " + Number(scoreValue || 0).toFixed(3) + " · " + (item.type || "文本块");

        var snippet = document.createElement("div");
        snippet.className = "vector-snippet";
        snippet.textContent = (item.text || "").slice(0, 180);

        card.append(name, sub, snippet);
      });
      els.evidence.appendChild(vectorGroup);
    }

    if (web.length) {
      var webGroup = makeGroup("网络来源", web.length);
      web.forEach(function (item) {
        var link = document.createElement("a");
        link.className = "web-card";
        link.href = safeUrl(item.url || "");
        link.target = "_blank";
        link.rel = "noopener noreferrer";

        var title = document.createElement("div");
        title.className = "web-title";
        title.textContent = item.title || "未命名网页";

        var domain = document.createElement("div");
        domain.className = "web-domain";
        domain.textContent = domainOf(item.url || "");

        var snippet = document.createElement("div");
        snippet.className = "web-snippet";
        snippet.textContent = item.content || "";

        link.append(title, domain, snippet);
        webGroup.appendChild(link);
      });
      els.evidence.appendChild(webGroup);
    }

    if (stats.context_chars) {
      var note = document.createElement("div");
      note.className = "evidence-sub";
      note.style.padding = "2px 2px 5px";
      note.textContent =
        "图谱上下文 " + stats.context_chars + " 字符 · 向量 " +
        (stats.vector_count || 0) + " 条 · 网络 " +
        (stats.web_count || 0) + " 条";
      els.evidence.appendChild(note);
    }
  }

  function setContext(context) {
    els.contextText.textContent = context || "暂无";
  }

  /* ------------------------------------------------------------------
     SSE
     ------------------------------------------------------------------ */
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

  /* ------------------------------------------------------------------
     问答
     ------------------------------------------------------------------ */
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
      return "无法连接本地服务，请确认程序仍在运行。";
    }
    return message;
  }

  async function sendQuestion(rawQuestion) {
    var question = String(rawQuestion || "").trim();
    if (!question || state.busy) {
      return;
    }

    hideWelcome();
    addMessage("user", question);
    var assistant = addMessage("assistant", "", { loading: true });
    setBusy(true);
    els.input.value = "";
    updateComposer();
    setContext("");
    state.lastMeta = null;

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
      var response = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: question }),
      });

      if (!response.ok) {
        var message = "请求失败（HTTP " + response.status + "）";
        try {
          var payload = await response.json();
          message = payload.error || message;
        } catch (error) {
          /* ignore */
        }
        throw new Error(message);
      }

      await readSSE(response, async function (event, data) {
        if (event === "meta") {
          gotMeta = true;
          state.lastMeta = data;
          renderEvidence(data);
          setContext(data.context || "");
          assistant.meta.textContent = "DeepSeek 正在综合回答";

          if (data.sources && data.sources.vector_error) {
            setStatus("向量检索异常 · 继续回答", "error", data.sources.vector_error);
          } else if (data.sources && data.sources.web_error) {
            setStatus("网络检索异常 · 已用图谱+向量", "error", data.sources.web_error);
          } else {
            var vectorBackend = (data.sources && data.sources.vector_backend) || "";
            setStatus(
              vectorBackend === "bge_m3" ? "三路检索已就绪" : "RAG 已就绪（向量回退）",
              "ok",
              "Neo4j + " + (vectorBackend || "vector") + " + Tavily + DeepSeek"
            );
          }
          return;
        }

        if (event === "delta" && data && data.content) {
          gotContent = true;
          streamedText += data.content;
          scheduleRender();
          return;
        }

        if (event === "done") {
          if (!streamedText.trim()) {
            streamedText = "模型没有返回内容，请换一种问法再试。";
          }
          assistant.meta.textContent = "综合问答助手 · " + nowLabel();
          assistant.body.innerHTML = renderMarkdown(streamedText);
          appendSourceChips(assistant.foot, state.lastMeta);
          scrollToBottom();
          return;
        }

        if (event === "error") {
          streamError = new Error(data.message || "问答失败");
        }
      });

      if (streamError) {
        throw streamError;
      }
      if (!gotMeta && !gotContent) {
        throw new Error("没有收到有效回答，请稍后再试");
      }
    } catch (error) {
      var msg = friendlyError(error);
      assistant.article.classList.add("error");
      assistant.meta.textContent = streamedText ? "回答中断" : "请求失败";
      assistant.body.innerHTML = renderMarkdown(
        (streamedText ? streamedText + "\n\n" : "") + "**错误：** " + msg
      );
    } finally {
      setBusy(false);
      scrollToBottom();
    }
  }

  /* ------------------------------------------------------------------
     状态与输入
     ------------------------------------------------------------------ */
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

  async function checkHealth() {
    try {
      var response = await fetch("/api/health", { cache: "no-store" });
      var data = await response.json();
      var kg = data.kg || {};
      var deepseek = data.deepseek || {};
      var tavily = data.tavily || {};
      var vector = data.vector || {};

      if (kg.instances) {
        els.statInstances.textContent = String(kg.instances);
      }
      if (kg.entities) {
        els.statEntities.textContent = String(kg.entities);
      }
      if (kg.properties) {
        els.statProperties.textContent = String(kg.properties);
      }
      if (kg.relations) {
        els.statRelations.textContent = String(kg.relations);
      }
      if (els.dataBanner && kg.instances) {
        var vectorLabel = vector.backend === "bge_m3"
          ? "BGE-M3 向量已启用"
          : (vector.backend === "local_tfidf" ? "TF-IDF 向量回退" : "向量未启用");
        els.dataBanner.innerHTML =
          "<b>三路检索模式</b> · 图谱 " + kg.instances +
          " 个实例 · " + vectorLabel +
          " · " + (tavily.configured ? "Tavily 网络已配置" : "网络未配置");
      }

      if (!kg.ready) {
        setStatus("图谱数据未加载", "error", kg.error || "");
      } else if (!deepseek.ready) {
        setStatus("缺少 DeepSeek Key", "error", "请检查 .env");
      } else if (!vector.ready) {
        setStatus("仅图谱+网络模式", "error", vector.error || "向量检索未就绪");
      } else if (!tavily.configured) {
        setStatus("仅图谱+向量模式", "error", "未配置 TAVILY_API_KEY");
      } else if (vector.backend === "bge_m3") {
        setStatus("三路 RAG 已就绪", "ok", "Neo4j + BGE-M3 + Tavily + " + (deepseek.model_name || deepseek.model || "DeepSeek-V4.1-Flash"));
      } else {
        setStatus("RAG 已就绪（向量回退）", "ok", (vector.note || "本地 TF-IDF 向量") + " + Tavily + " + (deepseek.model_name || deepseek.model || "DeepSeek-V4.1-Flash"));
      }
    } catch (error) {
      setStatus("服务未启动", "error", "请确认 Flask 服务仍在运行");
    }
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
      '<div class="evidence-empty"><div class="empty-graphic" aria-hidden="true"><span></span><span></span><span></span><span></span></div><p>提问后，这里会同时显示图谱、向量和网络三类证据。</p></div>';
    els.evidenceCount.textContent = "0";
    els.contextText.textContent = "暂无";
    els.contextBox.open = false;
    state.lastMeta = null;
    els.input.focus();
    bindSuggestions();
    checkHealth();
  });

  checkHealth();
  bindSuggestions();
  updateComposer();
  window.setInterval(checkHealth, 60000);
})();

