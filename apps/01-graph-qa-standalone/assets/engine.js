/*
 * 浏览器端知识图谱检索引擎。
 * 不依赖服务器：直接在本地 graph-data.js 上完成关键词召回、子图扩展和上下文拼装。
 */
(function (global) {
  "use strict";

  var STOP_PHRASES = [
    "是什么", "有哪些", "有什么", "为什么", "怎么样", "怎么", "如何",
    "多少", "是否", "以及", "请介绍", "介绍一下", "请问", "帮我",
    "告诉我", "之间的关系", "之间", "关系", "哪些", "什么",
    "用在", "用于", "采用", "使用", "属于", "位于", "分布在",
    "的", "了", "吗", "呢", "呀", "啊", "和", "与", "及", "或",
  ].sort(function (a, b) { return b.length - a.length; });

  var TOKEN_RE = /[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9_\-\u4e00-\u9fff]*/g;
  var PUNCT_RE = /[？?！!。，,；;：:、\n\r\t（）()\[\]【】《》"'“”‘’]+/g;

  var MAX_PROPERTIES = 28;
  var MAX_RELATIONS = 12;
  var MAX_CONTEXT_CHARS = 9000;

  var SYSTEM_PROMPT = [
    "你是“凡口铅锌矿知识图谱问答助手”，服务于地质、采矿和矿山工程领域。",
    "",
    "你必须遵守以下规则：",
    "1. 只依据【知识图谱上下文】回答，不要使用上下文之外的事实，也不要凭常识补全。",
    "2. 如果上下文没有足够信息，直接说明“知识图谱中未找到足够信息”，并建议用户换一种问法；禁止编造数字、年份、地点、人名或文献。",
    "3. 上下文中的属性值可能来自不同资料，若同一属性存在多个值，如实列出，并说明“不同资料存在差异”，不要擅自选定唯一答案。",
    "4. 回答使用中文，先给结论，再给依据；适当分点，不要过长。",
    "5. 提到关键结论时，用括号标注来源实例，例如“凡口铅锌矿（矿区）”。",
    "6. 涉及关系时，注意方向：A -[关系]-> B 表示 A 指向 B，不要反向表述。",
    "7. 不要输出“上下文”“提示词”“系统消息”等实现细节，直接回答用户。",
    "8. 如果用户问题与矿产、地质、采矿、矿山工程无关，简短说明本系统只回答该知识图谱范围内的问题。",
  ].join("\n");

  var NO_CONTEXT_ANSWER =
    "知识图谱中未检索到与这个问题足够相关的信息。\n\n" +
    "可以尝试换一种问法，例如直接提到具体实例或类别，如" +
    "“凡口铅锌矿的矿床类型”“VCR法用在哪些采场”“F3断层的作用”。";

  function isStrongTerm(term) {
    return term.length >= 3 || /[A-Za-z0-9]/.test(term);
  }

  function extractTerms(question, data) {
    var original = String(question || "").trim();
    if (!original) {
      return [];
    }

    var text = original;
    STOP_PHRASES.forEach(function (phrase) {
      text = text.split(phrase).join(" ");
    });
    text = text.replace(PUNCT_RE, " ");
    var matches = text.match(TOKEN_RE) || [];
    var seen = Object.create(null);
    var terms = [];

    function addTerm(token) {
      token = String(token || "").replace(/^[_\-]+|[_\-]+$/g, "").slice(0, 24);
      if (token.length < 2) {
        return;
      }
      var key = token.toLowerCase();
      if (seen[key]) {
        return;
      }
      seen[key] = true;
      terms.push(token);
    }

    matches.forEach(addTerm);

    // 用图谱里的真实名称/属性名做“词典匹配”，解决“石炭系地层”这类复合词切不开的问题。
    if (data && Array.isArray(data.vocabulary)) {
      data.vocabulary.forEach(function (word) {
        if (original.indexOf(word) >= 0) {
          addTerm(word);
        }
      });
    }

    if (!terms.length) {
      addTerm(original.replace(PUNCT_RE, " ").trim().slice(0, 32));
    }
    return terms.slice(0, 12);
  }

  function prepare(data) {
    if (!data || !Array.isArray(data.instances)) {
      throw new Error("图谱数据为空或格式不正确");
    }
    if (data.__prepared) {
      return data;
    }
    var byUid = Object.create(null);
    var byName = Object.create(null);
    var vocabulary = Object.create(null);

    function addWord(word) {
      word = String(word || "").trim();
      if (word.length >= 2 && word.length <= 24) {
        vocabulary[word] = true;
      }
    }

    data.instances.forEach(function (instance) {
      instance.properties = instance.properties || [];
      instance.relations = instance.relations || [];
      byUid[instance.uid] = instance;
      if (!byName[instance.name]) {
        byName[instance.name] = [];
      }
      byName[instance.name].push(instance);
      addWord(instance.name);
      addWord(instance.entity);
      instance.properties.forEach(function (pair) {
        addWord(pair[0]);
      });
      instance.relations.forEach(function (rel) {
        addWord(rel.relation);
      });
    });
    (data.entities || []).forEach(function (entity) {
      addWord(entity.name);
    });

    data.byUid = byUid;
    data.byName = byName;
    data.vocabulary = Object.keys(vocabulary).sort(function (a, b) {
      return b.length - a.length;
    });
    data.__prepared = true;
    return data;
  }

  function scoreInstance(instance, question, terms) {
    var name = instance.name || "";
    var entity = instance.entity || "";
    var score = 0;
    var nameHit = false;
    var specificNameHit = false;
    var entityHit = false;
    var keyMatches = 0;
    var strongKeyMatches = 0;
    var valueMatches = 0;
    var strongValueMatches = 0;

    if (name && question.indexOf(name) >= 0) {
      score += 60;
      nameHit = true;
      specificNameHit = true;
    }

    terms.forEach(function (term) {
      var strong = isStrongTerm(term);
      if (name === term) {
        score += 50;
        nameHit = true;
        specificNameHit = true;
      } else if (name.indexOf(term) >= 0) {
        score += 12 + Math.min(term.length, 8) * 3;
        nameHit = true;
        if (strong) {
          specificNameHit = true;
        }
      }
      if (entity && entity.indexOf(term) >= 0) {
        score += 8;
        entityHit = true;
      }
      instance.properties.forEach(function (pair) {
        var key = pair[0] || "";
        var value = pair[1] || "";
        if (key.indexOf(term) >= 0) {
          score += 8 + Math.min(term.length, 6);
          keyMatches += 1;
          if (strong) {
            strongKeyMatches += 1;
          }
        }
        if (value.indexOf(term) >= 0) {
          score += 1;
          valueMatches += 1;
          if (strong) {
            strongValueMatches += 1;
          }
        }
      });
      instance.relations.forEach(function (rel) {
        if ((rel.target_name || "").indexOf(term) >= 0) {
          score += 4;
        }
        if ((rel.relation || "").indexOf(term) >= 0) {
          score += 3;
        }
      });
    });

    score += Math.log(Math.max(instance.properties.length, 0) + 1) * 0.8;
    return {
      score: score,
      nameHit: nameHit,
      specificNameHit: specificNameHit,
      entityHit: entityHit,
      keyMatches: keyMatches,
      strongKeyMatches: strongKeyMatches,
      valueMatches: valueMatches,
      strongValueMatches: strongValueMatches,
    };
  }

  function rankProperties(properties, terms) {
    var seen = Object.create(null);
    var scored = [];
    properties.forEach(function (pair) {
      var key = String(pair[0] || "");
      var value = String(pair[1] || "");
      if (!key) {
        return;
      }
      var pairKey = key + "\u0000" + value;
      if (seen[pairKey]) {
        return;
      }
      seen[pairKey] = true;
      var score = 0;
      terms.forEach(function (term) {
        if (key.indexOf(term) >= 0) {
          score += 20;
        }
        if (value.indexOf(term) >= 0) {
          score += 1;
        }
      });
      scored.push({ key: key, value: value, score: score });
    });

    scored.sort(function (a, b) {
      if (b.score !== a.score) {
        return b.score - a.score;
      }
      return (a.key + a.value).localeCompare(b.key + b.value, "zh-CN");
    });

    var result = scored.filter(function (item) { return item.score > 0; });
    var byKey = Object.create(null);
    scored.forEach(function (item) {
      if (item.score > 0) {
        return;
      }
      var count = byKey[item.key] || 0;
      if (count >= 2) {
        return;
      }
      byKey[item.key] = count + 1;
      result.push(item);
    });
    return result;
  }

  function rankRelations(relations, terms) {
    var seen = Object.create(null);
    var scored = [];
    relations.forEach(function (rel) {
      var relation = rel.relation || rel.type || "";
      var target = rel.target_name || "";
      var targetEntity = rel.target_entity || "";
      var key = relation + "\u0000" + target + "\u0000" + targetEntity + "\u0000" + (rel.direction || "");
      if (seen[key]) {
        return;
      }
      seen[key] = true;
      var score = 0;
      terms.forEach(function (term) {
        if (relation.indexOf(term) >= 0) {
          score += 5;
        }
        if (target.indexOf(term) >= 0) {
          score += 5;
        }
        if (targetEntity.indexOf(term) >= 0) {
          score += 2;
        }
      });
      scored.push({
        relation: relation,
        type: rel.type || relation,
        direction: rel.direction || "out",
        target_uid: rel.target_uid || "",
        target_name: target,
        target_entity: targetEntity,
        score: score,
      });
    });
    scored.sort(function (a, b) {
      if (b.score !== a.score) {
        return b.score - a.score;
      }
      return (a.relation + a.target_name).localeCompare(b.relation + b.target_name, "zh-CN");
    });
    return scored;
  }

  function buildContext(selected, terms) {
    var blocks = [];
    var sources = {
      instances: [],
      entities: [],
      properties: [],
      relations: [],
    };
    var seenEntities = Object.create(null);
    var seenProps = Object.create(null);
    var seenRels = Object.create(null);

    for (var i = 0; i < selected.length; i += 1) {
      var instance = selected[i];
      var props = rankProperties(instance.properties, terms).slice(0, MAX_PROPERTIES);
      var rels = rankRelations(instance.relations, terms).slice(0, MAX_RELATIONS);
      var lines = ["【实例】" + instance.name + "（类别：" + instance.entity + "）"];

      if (props.length) {
        lines.push("属性：");
        props.forEach(function (prop) {
          lines.push("- " + prop.key + ": " + prop.value);
        });
      }
      if (rels.length) {
        lines.push("关系：");
        rels.forEach(function (rel) {
          if (rel.direction === "out") {
            lines.push(
              "- " + instance.name + " -[" + rel.relation + "]-> " +
              rel.target_name + "（" + rel.target_entity + "）"
            );
          } else {
            lines.push(
              "- " + rel.target_name + "（" + rel.target_entity + "） -[" +
              rel.relation + "]-> " + instance.name
            );
          }
        });
      }

      var block = lines.join("\n");
      if (blocks.join("\n\n").length + block.length > MAX_CONTEXT_CHARS) {
        break;
      }
      blocks.push(block);

      sources.instances.push({
        uid: instance.uid,
        name: instance.name,
        entity: instance.entity,
        property_count: props.length,
        relation_count: rels.length,
      });
      if (instance.entity && !seenEntities[instance.entity]) {
        seenEntities[instance.entity] = true;
        sources.entities.push({ name: instance.entity });
      }
      props.forEach(function (prop) {
        var key = instance.name + "\u0000" + prop.key;
        if (!seenProps[key]) {
          seenProps[key] = true;
          sources.properties.push({
            instance: instance.name,
            key: prop.key,
            value: prop.value,
          });
        }
      });
      rels.forEach(function (rel) {
        var key = instance.name + "\u0000" + rel.relation + "\u0000" + rel.target_name + "\u0000" + rel.direction;
        if (!seenRels[key]) {
          seenRels[key] = true;
          sources.relations.push({
            source: rel.direction === "out" ? instance.name : rel.target_name,
            relation: rel.relation,
            target: rel.direction === "out" ? rel.target_name : instance.name,
          });
        }
      });
    }

    var context = blocks.join("\n\n");
    if (context.length > MAX_CONTEXT_CHARS) {
      context = context.slice(0, MAX_CONTEXT_CHARS).replace(/\n[^\n]*$/, "") + "\n……";
    }
    return { context: context, sources: sources };
  }

  function retrieve(question, data, maxInstances) {
    var prepared = prepare(data);
    var terms = extractTerms(question, prepared);
    var limit = maxInstances || 7;
    var candidates = [];

    prepared.instances.forEach(function (instance) {
      var info = scoreInstance(instance, question, terms);
      if (info.score <= 0 && !info.nameHit && !info.entityHit) {
        return;
      }
      var exactName = instance.name && question.indexOf(instance.name) >= 0;
      var entityInQuestion = instance.entity && question.indexOf(instance.entity) >= 0;
      var priority = 0;
      if (exactName) {
        priority = 3;
      } else if (info.strongKeyMatches > 0) {
        priority = 2;
      } else if (entityInQuestion && (info.strongValueMatches > 0 || info.specificNameHit)) {
        priority = 2;
      } else if (info.specificNameHit) {
        priority = 1;
      } else if (entityInQuestion) {
        priority = 1;
      } else if (info.valueMatches > 0) {
        priority = 1;
      }
      candidates.push({
        instance: instance,
        score: info.score,
        priority: priority,
      });
    });

    if (!candidates.length) {
      return {
        context: "",
        sources: { instances: [], entities: [], properties: [], relations: [] },
        stats: {
          instances: 0,
          properties: 0,
          relations: 0,
          context_chars: 0,
          terms: terms,
        },
        terms: terms,
      };
    }

    // 同名实例只保留分数最高的一个
    var byName = Object.create(null);
    candidates.forEach(function (item) {
      var name = item.instance.name || item.instance.uid;
      var current = byName[name];
      if (!current || item.priority > current.priority ||
          (item.priority === current.priority && item.score > current.score)) {
        byName[name] = item;
      }
    });

    var ranked = Object.keys(byName).map(function (name) { return byName[name]; });
    ranked.sort(function (a, b) {
      if (b.priority !== a.priority) {
        return b.priority - a.priority;
      }
      return b.score - a.score;
    });

    var strong = ranked.filter(function (item) { return item.priority >= 2; });
    var weak = ranked.filter(function (item) { return item.priority === 1; });
    var selected = strong.length >= 3 ? strong : strong.concat(weak.slice(0, 3 - strong.length));
    if (selected.length < 3) {
      ranked.forEach(function (item) {
        if (selected.indexOf(item) < 0 && selected.length < 3) {
          selected.push(item);
        }
      });
    }
    selected = selected.slice(0, limit).map(function (item) { return item.instance; });

    var built = buildContext(selected, terms);
    var propertyCount = built.sources.properties.length;
    var relationCount = built.sources.relations.length;
    return {
      context: built.context,
      sources: built.sources,
      stats: {
        instances: built.sources.instances.length,
        properties: propertyCount,
        relations: relationCount,
        context_chars: built.context.length,
        terms: terms,
      },
      terms: terms,
    };
  }

  function buildMessages(question, context) {
    return [
      { role: "system", content: SYSTEM_PROMPT },
      {
        role: "user",
        content:
          "【知识图谱上下文】\n" + context +
          "\n\n【用户问题】\n" + question +
          "\n\n请严格依据上面的知识图谱上下文回答。",
      },
    ];
  }

  var api = {
    extractTerms: extractTerms,
    prepare: prepare,
    retrieve: retrieve,
    buildMessages: buildMessages,
    SYSTEM_PROMPT: SYSTEM_PROMPT,
    NO_CONTEXT_ANSWER: NO_CONTEXT_ANSWER,
  };

  global.KGEngine = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
