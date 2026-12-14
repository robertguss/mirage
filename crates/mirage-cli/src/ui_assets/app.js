(() => {
  const state = {
    view: "overview",
    snapshot: null,
    includeSuperseded: false,
    asOf: "",
    selectedNodeId: null,
    proposalName: "",
    proposalText: "",
    speculation: null,
    notice: null,
    lastUndo: null,
    pendingHash: null,
    ownerToken: sessionStorage.getItem("mirage_owner_token") || "",
    adminToken: sessionStorage.getItem("mirage_admin_token") || "",
    needsAdminAuth: false,
  };

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined || v === false) continue;
        if (k === "class") node.className = v;
        else if (k === "text") node.textContent = String(v);
        else if (k.startsWith("on") && typeof v === "function") {
          node.addEventListener(k.slice(2).toLowerCase(), v);
        } else if (v === true) node.setAttribute(k, "");
        else node.setAttribute(k, String(v));
      }
    }
    if (children) {
      const list = Array.isArray(children) ? children : [children];
      for (const child of list) {
        if (child === null || child === undefined || child === false) continue;
        if (typeof child === "string" || typeof child === "number") {
          node.appendChild(document.createTextNode(String(child)));
        } else {
          node.appendChild(child);
        }
      }
    }
    return node;
  }

  function svgEl(tag, attrs, children) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v === null || v === undefined) continue;
        if (k === "text") node.textContent = String(v);
        else if (k.startsWith("on") && typeof v === "function") {
          node.addEventListener(k.slice(2).toLowerCase(), v);
        } else node.setAttribute(k, String(v));
      }
    }
    if (children) {
      for (const c of children) {
        if (c) node.appendChild(c);
      }
    }
    return node;
  }

  function apiHeaders(isPost) {
    const h = {};
    if (isPost) h["Content-Type"] = "application/json";
    if (state.adminToken) h["X-Mirage-Admin-Token"] = state.adminToken;
    if (state.ownerToken) h["X-Mirage-Owner-Token"] = state.ownerToken;
    return h;
  }

  async function apiFetch(path, options) {
    const isPost = options && options.method === "POST";
    const resp = await fetch(path, {
      method: isPost ? "POST" : "GET",
      headers: apiHeaders(isPost),
      body: isPost ? JSON.stringify(options.body || {}) : undefined,
    });
    const data = await resp.json().catch(() => ({ ok: false, message: "Invalid JSON response" }));
    if (resp.status === 401) {
      state.needsAdminAuth = true;
      openAuthDrawer(true);
      throw new Error(data.message || "Access token required");
    }
    if (resp.status === 403 && data.code === "W020_OWNER_REQUIRED") {
      openAuthDrawer(false);
      throw new Error("Owner token required to authorize or undo decisions.");
    }
    if (!resp.ok || data.ok === false) {
      throw new Error(data.message || "Request failed");
    }
    return data;
  }

  function setNotice(kind, message, action) {
    state.notice = { kind, message, action: action || null };
    renderNotice();
  }

  function clearNotice() {
    state.notice = null;
    renderNotice();
  }

  function renderNotice() {
    const wrap = document.getElementById("notice-wrap");
    wrap.textContent = "";
    if (!state.notice) return;
    const cls = state.notice.kind === "ok"
      ? "notice is-ok"
      : state.notice.kind === "warn"
      ? "notice is-warn"
      : "notice";
    const right = el("div", { class: "controls-bar" }, [
      state.notice.action
        ? el("button", {
            type: "button",
            class: "link-action",
            text: state.notice.action.label,
            onClick: state.notice.action.run,
          })
        : null,
      el("button", {
        type: "button",
        class: "link-action",
        text: "Dismiss",
        onClick: clearNotice,
      }),
    ]);
    wrap.appendChild(
      el("div", { class: cls }, [el("span", { text: state.notice.message }), right]),
    );
  }

  function openAuthDrawer(includeAdmin) {
    const drawer = document.getElementById("auth-drawer");
    const adminWrap = document.getElementById("admin-token-wrap");
    const title = document.getElementById("auth-title");
    adminWrap.hidden = !includeAdmin && !state.needsAdminAuth;
    title.textContent = includeAdmin || state.needsAdminAuth
      ? "Enter access and owner tokens"
      : "Unlock owner actions";
    document.getElementById("admin-token-input").value = state.adminToken;
    document.getElementById("owner-token-input").value = state.ownerToken;
    drawer.hidden = false;
  }

  function closeAuthDrawer() {
    document.getElementById("auth-drawer").hidden = true;
  }

  function isUserEditing() {
    const active = document.activeElement;
    if (!active) return false;
    const tag = active.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
  }

  async function loadSnapshot(silent) {
    const params = new URLSearchParams();
    if (state.includeSuperseded) params.set("include_superseded", "1");
    if (state.asOf) params.set("as_of", state.asOf);
    const qs = params.toString() ? `?${params.toString()}` : "";
    try {
      const data = await apiFetch(`/api/snapshot${qs}`);
      state.snapshot = data;
      state.pendingHash = null;
      state.needsAdminAuth = false;
      document.getElementById("update-banner").hidden = true;
      updateChrome();
      maybeAutoPreviewProposal();
      renderView();
    } catch (err) {
      if (!silent) setNotice("warn", err.message);
    }
  }

  function updateChrome() {
    const snap = state.snapshot;
    if (!snap) return;
    document.title = `${snap.project_name} · Mirage`;
    document.getElementById("project-name").textContent = snap.project_name;
    const tx = snap.status ? snap.status.latest_tx : 0;
    document.getElementById("tx-counter").textContent = `tx ${tx}`;
    const keyBtn = document.getElementById("key-toggle");
    const locked = Boolean(snap.status && snap.status.owner_locked);
    keyBtn.hidden = !locked && !state.needsAdminAuth;
    keyBtn.textContent = state.ownerToken ? "Owner key saved" : "Owner key";
  }

  function nodesByKind(kind) {
    if (!state.snapshot || !state.snapshot.context) return [];
    return (state.snapshot.context.nodes || []).filter((n) => n.kind === kind);
  }

  function allNodes() {
    if (!state.snapshot || !state.snapshot.context) return [];
    return state.snapshot.context.nodes || [];
  }

  function allEdges() {
    if (!state.snapshot || !state.snapshot.context) return [];
    return state.snapshot.context.edges || [];
  }

  function nodeTitle(node) {
    if (!node) return "";
    const p = node.payload || {};
    return p.name || p.title || p.prompt || p.path || p.statement || node.id;
  }

  function plural(n, one, many) {
    return `${n} ${n === 1 ? one : many}`;
  }

  function setView(view) {
    state.view = view;
    if (window.location.hash !== `#${view}`) {
      history.replaceState(null, "", `#${view}`);
    }
    for (const btn of document.querySelectorAll(".nav-tab")) {
      const active = btn.dataset.view === view;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    }
    maybeAutoPreviewProposal();
    renderView();
  }

  function maybeAutoPreviewProposal() {
    if (state.view !== "proposals" || state.speculation || state.proposalText) return;
    const staged = (state.snapshot && state.snapshot.proposals) || [];
    if (staged.length === 0) return;
    state.proposalName = staged[0].name;
    state.proposalText = staged[0].events_json;
    runSpeculation(staged[0].events_json);
  }

  async function resolveQuestion(qid, choice, rationale) {
    const res = await apiFetch("/api/questions/resolve", {
      method: "POST",
      body: { question_id: qid, choice, rationale },
    });
    state.lastUndo = { question_id: qid, decision_id: res.decision_id };
    await loadSnapshot(true);
    setNotice("ok", `Decision recorded as ${res.decision_id}.`, {
      label: "Undo decision",
      run: () => reopenQuestion(qid, res.decision_id),
    });
  }

  async function reopenQuestion(qid, decisionId) {
    try {
      await apiFetch("/api/questions/reopen", {
        method: "POST",
        body: {
          question_id: qid,
          decision_id: decisionId || "",
          rationale: "Undone from Mirage dashboard",
        },
      });
      await loadSnapshot(true);
      setNotice("ok", `Reopened ${qid} via append-only compensating event.`);
    } catch (err) {
      setNotice("warn", err.message);
    }
  }

  async function retireImplLink(id) {
    try {
      await apiFetch("/api/impl-links/retire", {
        method: "POST",
        body: { id, reason: "Retired missing file link in Mirage dashboard" },
      });
      await loadSnapshot(true);
      setNotice("ok", `Retired implementation link ${id}.`);
    } catch (err) {
      setNotice("warn", err.message);
    }
  }

  function renderQuestionCard(q) {
    const p = q.payload || {};
    const options = Array.isArray(p.options) ? p.options : [];
    let selectedChoice = options.length > 0 ? options[0].label : "";
    let useCustom = options.length === 0;
    const customInput = el("input", {
      type: "text",
      placeholder: "Write the chosen behavior in plain English",
    });
    const rationaleInput = el("input", {
      type: "text",
      placeholder: "Why this choice fits your users",
    });
    const customWrap = el("label", { class: "field-label", hidden: !useCustom }, [
      el("span", { text: "Chosen behavior" }),
      customInput,
    ]);

    const radioGroup = el("fieldset", { class: "option-list" });
    function updateSelection(label, isCustom) {
      selectedChoice = label;
      useCustom = isCustom;
      customWrap.hidden = !isCustom;
      for (const row of radioGroup.querySelectorAll(".option-row")) {
        const checked = row.querySelector("input").checked;
        row.classList.toggle("is-selected", checked);
      }
    }

    options.forEach((opt, idx) => {
      const radio = el("input", {
        type: "radio",
        name: `choice_${q.id}`,
        value: opt.label || "",
        checked: idx === 0,
        onChange: () => updateSelection(opt.label || "", false),
      });
      radioGroup.appendChild(
        el("label", { class: idx === 0 ? "option-row is-selected" : "option-row" }, [
          radio,
          el("div", null, [
            el("div", { class: "option-title", text: opt.label || `Option ${idx + 1}` }),
            opt.consequence
              ? el("div", { class: "option-desc", text: opt.consequence })
              : null,
          ]),
        ]),
      );
    });

    if (options.length > 0) {
      const customRadio = el("input", {
        type: "radio",
        name: `choice_${q.id}`,
        value: "__custom__",
        onChange: () => updateSelection("", true),
      });
      radioGroup.appendChild(
        el("label", { class: "option-row" }, [
          customRadio,
          el("div", null, [
            el("div", { class: "option-title", text: "Something else" }),
            el("div", { class: "option-desc", text: "Write your own rule instead of the options above." }),
          ]),
        ]),
      );
    }

    const submitBtn = el("button", { type: "submit", class: "btn-primary", text: "Confirm decision" });
    const form = el("form", {
      class: "section-block",
      onSubmit: async (ev) => {
        ev.preventDefault();
        const choiceVal = useCustom ? customInput.value.trim() : selectedChoice.trim();
        const rationaleVal = rationaleInput.value.trim();
        if (!choiceVal) {
          setNotice("warn", "Pick an option or enter a custom behavior first.");
          return;
        }
        if (!rationaleVal) {
          setNotice("warn", "Add a brief rationale so future agents know why.");
          rationaleInput.focus();
          return;
        }
        submitBtn.disabled = true;
        try {
          await resolveQuestion(q.id, choiceVal, rationaleVal);
        } catch (err) {
          setNotice("warn", err.message);
        } finally {
          submitBtn.disabled = false;
        }
      },
    }, [
      radioGroup,
      customWrap,
      el("div", { class: "form-row" }, [
        el("label", { class: "field-label" }, [
          el("span", { text: "Why this choice?" }),
          rationaleInput,
        ]),
        submitBtn,
      ]),
    ]);

    return el("article", { class: "sheet" }, [
      el("div", null, [
        el("h2", { text: p.prompt || q.id }),
        el("p", { class: "item-sub", text: `Question ${q.id}` }),
      ]),
      p.example_case
        ? el("div", { class: "inset-band" }, [
            el("span", { class: "inset-label", text: "Concrete example" }),
            el("p", { text: p.example_case }),
          ])
        : null,
      form,
    ]);
  }

  function renderOverview(root) {
    const snap = state.snapshot;
    const questions = nodesByKind("question").filter(
      (q) => (q.payload || {}).status !== "resolved",
    );
    const drifted = (snap.drift && snap.drift.drifted_impl_links) || [];
    const staged = snap.proposals || [];
    const pendingCmp = (snap.comparisons || []).filter(
      (c) => (c.review_status || "pending") === "pending",
    );
    const pendingWorld =
      snap.world && snap.world.review && Array.isArray(snap.world.review.items)
        ? snap.world.review.items
        : [];
    const observations = nodesByKind("observation");

    const summaryParts = [
      plural(snap.status.active_nodes, "active record", "active records"),
      plural(questions.length, "open question", "open questions"),
      plural(drifted.length, "drifted file", "drifted files"),
    ];
    if (staged.length > 0) summaryParts.push(plural(staged.length, "staged proposal", "staged proposals"));
    if (pendingCmp.length > 0) {
      summaryParts.push(plural(pendingCmp.length, "shadow comparison", "shadow comparisons"));
    }
    if (pendingWorld.length > 0) {
      summaryParts.push(plural(pendingWorld.length, "pending obligation", "pending obligations"));
    }

    root.appendChild(
      el("div", { class: "page-head" }, [
        el("div", null, [
          el("h1", { text: "Steer what this application promises" }),
          el("p", { class: "page-summary", text: summaryParts.join(" · ") }),
        ]),
      ]),
    );

    const qSec = el("section", { class: "section-block" }, [
      el("h2", { text: "Open questions waiting for your call" }),
    ]);
    if (questions.length === 0) {
      qSec.appendChild(
        el("div", { class: "empty-state" }, [
          el("p", { text: "No open questions right now. All active rules are settled." }),
        ]),
      );
    } else {
      const list = el("div", { class: "sheet-list" });
      questions.forEach((q) => list.appendChild(renderQuestionCard(q)));
      qSec.appendChild(list);
    }
    root.appendChild(qSec);

    if (drifted.length > 0 || staged.length > 0 || pendingCmp.length > 0 || pendingWorld.length > 0) {
      const attn = el("section", { class: "section-block" }, [
        el("h2", { text: "Needs attention" }),
      ]);
      const items = el("div", { class: "ruled-list" });
      pendingCmp.forEach((c) => {
        const diffMsg = c.mismatched_cases === 0
          ? `${c.matched_cases}/${c.total_cases} matched, ready to approve swap`
          : `${plural(c.mismatched_cases, "mismatch", "mismatches")} across ${plural(c.bucket_count || 0, "diff group", "diff groups")}`;
        items.appendChild(
          el("div", { class: "ruled-item" }, [
            el("div", { class: "item-top" }, [
              el("h3", { text: `Shadow comparison ${c.name || "report"}: ${diffMsg}` }),
              el("button", {
                type: "button",
                class: "link-action",
                text: "Review in Proposals",
                onClick: () => setView("proposals"),
              }),
            ]),
            el("p", {
              class: "item-sub",
              text: `${c.baseline || "baseline"} vs ${c.candidate || "candidate"}`,
            }),
          ]),
        );
      });
      drifted.forEach((d) => {
        items.appendChild(
          el("div", { class: "ruled-item" }, [
            el("div", { class: "item-top" }, [
              el("h3", { text: `${d.path || d.id} is ${d.status}` }),
              el("button", {
                type: "button",
                class: "link-action",
                text: "Inspect in Data model",
                onClick: () => setView("model"),
              }),
            ]),
            el("p", {
              class: "item-sub",
              text: d.requires_owner_to_retire
                ? "Authorized implementation link. Owner token required to retire."
                : "Observed implementation link. Can be retired directly or replaced by an agent.",
            }),
          ]),
        );
      });
      staged.forEach((p) => {
        items.appendChild(
          el("div", { class: "ruled-item" }, [
            el("div", { class: "item-top" }, [
              el("h3", { text: `Staged proposal ${p.name} (${p.event_count} events)` }),
              el("button", {
                type: "button",
                class: "link-action",
                text: "Review diff",
                onClick: () => {
                  state.proposalName = p.name;
                  state.proposalText = p.events_json;
                  setView("proposals");
                  runSpeculation(p.events_json);
                },
              }),
            ]),
          ]),
        );
      });
      if (pendingWorld.length > 0) {
        items.appendChild(
          el("div", { class: "ruled-item" }, [
            el("div", { class: "item-top" }, [
              el("h3", { text: `${pendingWorld.length} provisional world obligations awaiting approval` }),
              el("button", {
                type: "button",
                class: "link-action",
                text: "Review in Proposals",
                onClick: () => setView("proposals"),
              }),
            ]),
          ]),
        );
      }
      attn.appendChild(items);
      root.appendChild(attn);
    }

    if (observations.length > 0) {
      const obsSec = el("section", { class: "section-block" }, [
        el("h2", { text: "Recorded observations and incidents" }),
      ]);
      const list = el("div", { class: "ruled-list" });
      observations.forEach((o) => {
        const p = o.payload || {};
        list.appendChild(
          el("div", { class: "ruled-item" }, [
            el("h3", { text: p.title || o.id }),
            el("p", { text: p.evidence || p.summary || JSON.stringify(p) }),
            el("p", { class: "item-sub", text: `${o.id} · ${o.authority}` }),
          ]),
        );
      });
      obsSec.appendChild(list);
      root.appendChild(obsSec);
    }
  }

  function renderGraphSvg(entities, capabilities, edges) {
    const leftX = 24;
    const rightX = 356;
    const boxW = 220;
    const boxH = 58;
    const rowGap = 20;
    const rows = Math.max(entities.length, capabilities.length, 1);
    const svgH = Math.max(180, rows * (boxH + rowGap) + 32);
    const svgW = 600;

    const coords = new Map();
    entities.forEach((e, i) => {
      coords.set(e.id, { x: leftX, y: 20 + i * (boxH + rowGap), side: "left", node: e });
    });
    capabilities.forEach((c, i) => {
      coords.set(c.id, { x: rightX, y: 20 + i * (boxH + rowGap), side: "right", node: c });
    });

    const selected = state.selectedNodeId;
    const connectedIds = new Set();
    if (selected) {
      connectedIds.add(selected);
      edges.forEach((ed) => {
        if (ed.from_id === selected) connectedIds.add(ed.to_id);
        if (ed.to_id === selected) connectedIds.add(ed.from_id);
      });
    }

    const svg = svgEl("svg", {
      class: "graph-svg",
      viewBox: `0 0 ${svgW} ${svgH}`,
      role: "img",
      "aria-label": "Entity and capability relationship diagram",
    });

    edges.forEach((ed) => {
      const a = coords.get(ed.from_id);
      const b = coords.get(ed.to_id);
      if (!a || !b) return;
      const hit = selected && (ed.from_id === selected || ed.to_id === selected);
      const dim = selected && !hit;
      let d;
      if (a.side === b.side) {
        const ax = a.side === "left" ? a.x : a.x + boxW;
        const ay = a.y + boxH / 2;
        const by = b.y + boxH / 2;
        const bend = a.side === "left" ? ax - 20 : ax + 20;
        d = `M ${ax} ${ay} C ${bend} ${ay}, ${bend} ${by}, ${ax} ${by}`;
      } else {
        const startX = a.side === "left" ? a.x + boxW : a.x;
        const endX = b.side === "left" ? b.x + boxW : b.x;
        const startY = a.y + boxH / 2;
        const endY = b.y + boxH / 2;
        const midX = (startX + endX) / 2;
        d = `M ${startX} ${startY} C ${midX} ${startY}, ${midX} ${endY}, ${endX} ${endY}`;
      }
      svg.appendChild(
        svgEl("path", {
          d,
          class: `graph-edge${hit ? " is-highlight" : ""}${dim ? " is-dim" : ""}`,
        }),
      );
    });

    for (const [id, info] of coords.entries()) {
      const isSelected = selected === id;
      const isDim = selected && !connectedIds.has(id);
      const stroke = isSelected ? "#1D4ED8" : "#C2CBD5";
      const fill = isSelected ? "#EFF6FF" : "#FFFFFF";
      const g = svgEl("g", {
        class: `graph-node${isDim ? " is-dim" : ""}`,
        tabindex: "0",
        role: "button",
        "aria-label": `${nodeTitle(info.node)} (${info.node.kind})`,
        onClick: () => {
          state.selectedNodeId = state.selectedNodeId === id ? "" : id;
          renderView();
        },
        onKeydown: (ev) => {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            state.selectedNodeId = state.selectedNodeId === id ? "" : id;
            renderView();
          }
        },
      }, [
        svgEl("rect", {
          x: info.x,
          y: info.y,
          width: boxW,
          height: boxH,
          rx: 6,
          fill,
          stroke,
          "stroke-width": isSelected ? "2" : "1.2",
        }),
        svgEl("text", {
          x: info.x + 14,
          y: info.y + 24,
          class: "graph-label",
          text: nodeTitle(info.node).slice(0, 26),
        }),
        svgEl("text", {
          x: info.x + 14,
          y: info.y + 42,
          class: "graph-sub",
          text: info.node.kind === "entity" ? "Entity" : "Capability",
        }),
      ]);
      svg.appendChild(g);
    }

    return svg;
  }

  function renderNodeDetail(node, nodesMap, edges) {
    if (!node) {
      return el("aside", { class: "sheet" }, [
        el("h3", { text: "Select an entity or capability" }),
        el("p", {
          class: "item-sub",
          text: "Click or tap any item in the map to inspect its connected decisions, promises, open questions, and source files.",
        }),
      ]);
    }
    const p = node.payload || {};
    const related = [];
    edges.forEach((ed) => {
      if (ed.from_id === node.id && nodesMap.has(ed.to_id)) {
        related.push({ rel: ed.rel, target: nodesMap.get(ed.to_id) });
      } else if (ed.to_id === node.id && nodesMap.has(ed.from_id)) {
        related.push({ rel: ed.rel, target: nodesMap.get(ed.from_id) });
      }
    });
    const relList = el("ul", { class: "kv-list" });
    related.forEach((r) => {
      relList.appendChild(
        el("li", null, [
          el("span", { class: "kv-key", text: `${r.rel} · ${r.target.kind}: ` }),
          nodeTitle(r.target),
        ]),
      );
    });
    return el("aside", { class: "sheet" }, [
      el("div", { class: "item-top" }, [
        el("h3", { text: nodeTitle(node) }),
        el("button", {
          type: "button",
          class: "link-action",
          text: "Show all",
          onClick: () => {
            state.selectedNodeId = "";
            renderView();
          },
        }),
      ]),
      p.summary ? el("p", { text: p.summary }) : null,
      el("p", { class: "item-sub", text: `${node.id} · ${node.authority}` }),
      related.length > 0
        ? el("div", { class: "section-block" }, [
            el("h3", { text: "Connected memory" }),
            relList,
          ])
        : el("p", { class: "item-sub", text: "No direct edges recorded yet." }),
    ]);
  }

  function renderDataModel(root) {
    const entities = nodesByKind("entity");
    const capabilities = nodesByKind("capability");
    const implLinks = nodesByKind("impl_link");
    const edges = allEdges();
    const nodesMap = new Map(allNodes().map((n) => [n.id, n]));
    if (state.selectedNodeId === null && capabilities.length > 0) {
      state.selectedNodeId = capabilities[0].id;
    }

    root.appendChild(
      el("div", { class: "page-head" }, [
        el("div", null, [
          el("h1", { text: "Data model and code map" }),
          el("p", {
            class: "page-summary",
            text: `${plural(entities.length, "entity", "entities")} · ${plural(capabilities.length, "capability", "capabilities")} · ${plural(implLinks.length, "linked file", "linked files")}`,
          }),
        ]),
      ]),
    );

    if (entities.length > 0 || capabilities.length > 0) {
      const selectedNode = state.selectedNodeId ? nodesMap.get(state.selectedNodeId) : null;
      root.appendChild(
        el("section", { class: "section-block" }, [
          el("h2", { text: "Entity and capability map" }),
          el("div", { class: "map-grid" }, [
            el("div", { class: "svg-stage" }, [renderGraphSvg(entities, capabilities, edges)]),
            renderNodeDetail(selectedNode, nodesMap, edges),
          ]),
        ]),
      );
    }

    const entSec = el("section", { class: "section-block" }, [
      el("h2", { text: "Entity schemas" }),
    ]);
    if (entities.length === 0) {
      entSec.appendChild(el("div", { class: "empty-state" }, [el("p", { text: "No entities recorded yet." })]));
    } else {
      entities.forEach((ent) => {
        const p = ent.payload || {};
        const fields = Array.isArray(p.fields) ? p.fields : [];
        const tbody = el("tbody");
        fields.forEach((f) => {
          tbody.appendChild(
            el("tr", null, [
              el("td", { text: f.name || "" }),
              el("td", { text: f.ty || "" }),
              el("td", { text: f.required === false ? "Optional" : "Required" }),
            ]),
          );
        });
        entSec.appendChild(
          el("div", { class: "section-block" }, [
            el("div", null, [
              el("h3", { text: p.name || ent.id }),
              p.summary ? el("p", { class: "item-sub", text: p.summary }) : null,
            ]),
            fields.length > 0
              ? el("div", { class: "table-scroll" }, [
                  el("table", null, [
                    el("thead", null, [
                      el("tr", null, [
                        el("th", { text: "Field" }),
                        el("th", { text: "Type" }),
                        el("th", { text: "Requirement" }),
                      ]),
                    ]),
                    tbody,
                  ]),
                ])
              : el("p", { class: "item-sub", text: "No fields declared." }),
          ]),
        );
      });
    }
    root.appendChild(entSec);

    const fileSec = el("section", { class: "section-block" }, [
      el("h2", { text: "Linked implementation files" }),
    ]);
    if (implLinks.length === 0) {
      fileSec.appendChild(
        el("div", { class: "empty-state" }, [el("p", { text: "No implementation files linked yet." })]),
      );
    } else {
      const tbody = el("tbody");
      implLinks.forEach((link) => {
        const p = link.payload || {};
        const drift = link.drift_status || "fresh";
        const statusCls = drift === "fresh" ? "status-ok" : "status-warn";
        const statusText = drift === "fresh" ? "Fresh" : drift === "missing" ? "Missing" : "Changed";
        const actionCell = drift === "missing"
          ? el("button", {
              type: "button",
              class: "link-action is-warn",
              text: "Retire missing link",
              onClick: () => retireImplLink(link.id),
            })
          : el("span", { class: "status-muted", text: link.authority });
        tbody.appendChild(
          el("tr", null, [
            el("td", { text: p.path || link.id }),
            el("td", { text: p.symbol || p.role || "" }),
            el("td", { class: statusCls, text: statusText }),
            el("td", null, [actionCell]),
          ]),
        );
      });
      fileSec.appendChild(
        el("div", { class: "table-scroll" }, [
          el("table", null, [
            el("thead", null, [
              el("tr", null, [
                el("th", { text: "File path" }),
                el("th", { text: "Symbol or role" }),
                el("th", { text: "Drift status" }),
                el("th", { text: "Action" }),
              ]),
            ]),
            tbody,
          ]),
        ]),
      );
    }
    root.appendChild(fileSec);
  }

  function renderDecisions(root) {
    const snap = state.snapshot;
    const decisions = nodesByKind("decision").sort((a, b) => (b.tx || 0) - (a.tx || 0));
    const promises = nodesByKind("promise");
    const latestTx = snap.status ? snap.status.latest_tx : 0;

    const txSelect = el("select", {
      "aria-label": "View memory as of transaction",
      onChange: (ev) => {
        state.asOf = ev.target.value;
        loadSnapshot(false);
      },
    }, [el("option", { value: "", text: `Latest (tx ${latestTx})` })]);

    const txPoints = Array.from(
      new Set(allNodes().map((n) => n.tx).filter((t) => Number.isFinite(t) && t > 0)),
    ).sort((a, b) => b - a);
    txPoints.forEach((t) => {
      txSelect.appendChild(
        el("option", {
          value: String(t),
          text: `As of tx ${t}`,
          selected: state.asOf === String(t),
        }),
      );
    });

    root.appendChild(
      el("div", { class: "page-head" }, [
        el("div", null, [
          el("h1", { text: "Decisions and promises" }),
          el("p", {
            class: "page-summary",
            text: `${plural(decisions.length, "decision", "decisions")} · ${plural(promises.length, "active promise", "active promises")}`,
          }),
        ]),
        el("div", { class: "controls-bar" }, [
          el("div", { class: "segmented", role: "group", "aria-label": "Decision history filter" }, [
            el("button", {
              type: "button",
              class: state.includeSuperseded ? "seg-btn" : "seg-btn is-active",
              text: "Active only",
              onClick: () => {
                state.includeSuperseded = false;
                loadSnapshot(false);
              },
            }),
            el("button", {
              type: "button",
              class: state.includeSuperseded ? "seg-btn is-active" : "seg-btn",
              text: "Include superseded",
              onClick: () => {
                state.includeSuperseded = true;
                loadSnapshot(false);
              },
            }),
          ]),
          el("label", { class: "inline-select" }, [el("span", { text: "History" }), txSelect]),
        ]),
      ]),
    );

    const decSec = el("section", { class: "section-block" }, [
      el("h2", { text: "Decision timeline" }),
    ]);
    if (decisions.length === 0) {
      decSec.appendChild(el("div", { class: "empty-state" }, [el("p", { text: "No decisions recorded at this transaction." })]));
    } else {
      const list = el("div", { class: "ruled-list" });
      decisions.forEach((d) => {
        const p = d.payload || {};
        const rejected = Array.isArray(p.rejected_alternatives) ? p.rejected_alternatives : [];
        const canUndo = Boolean(p.resolved_question) && d.authority !== "superseded" && !state.asOf;
        list.appendChild(
          el("article", { class: d.authority === "superseded" ? "ruled-item is-superseded" : "ruled-item" }, [
            el("div", { class: "item-top" }, [
              el("h3", { text: p.title || d.id }),
              el("div", { class: "controls-bar" }, [
                el("span", { class: "item-sub", text: `${d.authority} · tx ${d.tx}` }),
                canUndo
                  ? el("button", {
                      type: "button",
                      class: "link-action",
                      text: "Undo decision",
                      onClick: () => reopenQuestion(p.resolved_question, d.id),
                    })
                  : null,
              ]),
            ]),
            p.choice ? el("p", { text: p.choice }) : null,
            p.rationale ? el("p", { class: "item-sub", text: `Rationale: ${p.rationale}` }) : null,
            rejected.length > 0
              ? el("p", { class: "item-sub", text: `Rejected alternatives: ${rejected.join("; ")}` })
              : null,
          ]),
        );
      });
      decSec.appendChild(list);
    }
    root.appendChild(decSec);

    const promSec = el("section", { class: "section-block" }, [
      el("h2", { text: "Active promises" }),
    ]);
    if (promises.length === 0) {
      promSec.appendChild(el("div", { class: "empty-state" }, [el("p", { text: "No promises recorded yet." })]));
    } else {
      const list = el("div", { class: "ruled-list" });
      promises.forEach((pr) => {
        const p = pr.payload || {};
        list.appendChild(
          el("article", { class: "ruled-item" }, [
            el("div", { class: "item-top" }, [
              el("h3", { text: p.title || pr.id }),
              el("span", { class: "item-sub", text: p.audience ? `For ${p.audience}` : pr.authority }),
            ]),
            p.statement ? el("p", { text: p.statement }) : null,
          ]),
        );
      });
      promSec.appendChild(list);
    }
    root.appendChild(promSec);

    if (snap.world && snap.world.verify && Array.isArray(snap.world.verify.results)) {
      const verifySec = el("section", { class: "section-block" }, [
        el("h2", { text: "Executable world obligation checks" }),
      ]);
      const tbody = el("tbody");
      snap.world.verify.results.forEach((r) => {
        tbody.appendChild(
          el("tr", null, [
            el("td", { text: r.title || r.id }),
            el("td", { text: r.status || "" }),
            el("td", {
              class: r.passed ? "status-ok" : "status-warn",
              text: r.passed ? "Passing" : "Failing",
            }),
          ]),
        );
      });
      verifySec.appendChild(
        el("div", { class: "table-scroll" }, [
          el("table", null, [
            el("thead", null, [
              el("tr", null, [
                el("th", { text: "Obligation" }),
                el("th", { text: "Authority" }),
                el("th", { text: "Check result" }),
              ]),
            ]),
            tbody,
          ]),
        ]),
      );
      root.appendChild(verifySec);
    }
  }

  async function runSpeculation(rawText) {
    try {
      const res = await apiFetch("/api/speculate", {
        method: "POST",
        body: { events_json: rawText },
      });
      state.speculation = res;
      renderView();
    } catch (err) {
      setNotice("warn", err.message);
    }
  }

  function renderPayloadKv(node) {
    const p = (node && node.payload) || {};
    const list = el("ul", { class: "kv-list" });
    list.appendChild(
      el("li", null, [el("span", { class: "kv-key", text: "Authority: " }), node.authority || ""]),
    );
    Object.entries(p).forEach(([k, v]) => {
      const val = typeof v === "string" ? v : JSON.stringify(v);
      list.appendChild(
        el("li", null, [el("span", { class: "kv-key", text: `${k}: ` }), val]),
      );
    });
    return list;
  }

  function renderSpeculationResult(spec) {
    const added = spec.added_node_details || [];
    const removed = spec.removed_node_details || [];
    const modified = spec.modified_nodes || [];
    const blast = spec.blast_radius_nodes || [];

    const container = el("section", { class: "section-block" }, [
      el("div", { class: "section-header" }, [
        el("h2", { text: "Side-by-side behavioral impact" }),
        el("span", {
          class: "meta-line",
          text: `Read-only preview (tx ${spec.base_tx} to tx ${spec.simulated_tx}): ${added.length} added, ${modified.length} changed, ${removed.length} superseded`,
        }),
      ]),
    ]);

    if (modified.length > 0) {
      modified.forEach((m) => {
        container.appendChild(
          el("article", { class: "sheet" }, [
            el("h3", { text: `Modified: ${m.id}` }),
            el("div", { class: "diff-grid" }, [
              el("div", { class: "diff-col" }, [
                el("span", { class: "inset-label", text: "Before" }),
                renderPayloadKv(m.before),
              ]),
              el("div", { class: "diff-col" }, [
                el("span", { class: "inset-label", text: "After proposal" }),
                renderPayloadKv(m.after),
              ]),
            ]),
          ]),
        );
      });
    }

    if (added.length > 0 || removed.length > 0) {
      container.appendChild(
        el("article", { class: "sheet" }, [
          el("div", { class: "diff-grid" }, [
            el("div", { class: "diff-col" }, [
              el("span", { class: "inset-label", text: `Superseded or removed (${removed.length})` }),
              removed.length === 0
                ? el("p", { class: "item-sub", text: "None" })
                : el(
                    "ul",
                    { class: "kv-list" },
                    removed.map((n) => el("li", { text: `${nodeTitle(n)} (${n.id})` })),
                  ),
            ]),
            el("div", { class: "diff-col" }, [
              el("span", { class: "inset-label", text: `Added (${added.length})` }),
              added.length === 0
                ? el("p", { class: "item-sub", text: "None" })
                : el(
                    "ul",
                    { class: "kv-list" },
                    added.map((n) => el("li", { text: `${nodeTitle(n)} (${n.id})` })),
                  ),
            ]),
          ]),
        ]),
      );
    }

    if (blast.length > 0) {
      const list = el("div", { class: "ruled-list" });
      blast.forEach((b) => {
        list.appendChild(
          el("div", { class: "ruled-item" }, [
            el("div", { class: "item-top" }, [
              el("h3", { text: nodeTitle(b) }),
              el("span", { class: "item-sub", text: `${b.kind} · ${b.authority}` }),
            ]),
          ]),
        );
      });
      container.appendChild(el("h3", { text: `Downstream blast radius (${blast.length} affected records)` }));
      container.appendChild(list);
    }

    const applyBtn = el("button", {
      type: "button",
      class: "btn-primary",
      text: "Apply proposal to memory",
      onClick: async () => {
        applyBtn.disabled = true;
        try {
          await apiFetch("/api/proposals/apply", {
            method: "POST",
            body: {
              events_json: state.proposalText,
              proposal_name: state.proposalName || undefined,
            },
          });
          state.speculation = null;
          state.proposalName = "";
          state.proposalText = "";
          await loadSnapshot(true);
          setNotice("ok", "Proposal applied to .mirage/facts.jsonl.");
        } catch (err) {
          setNotice("warn", err.message);
        } finally {
          applyBtn.disabled = false;
        }
      },
    });

    const footerActions = el("div", { class: "controls-bar" }, [
      applyBtn,
      state.proposalName
        ? el("button", {
            type: "button",
            class: "link-action is-warn",
            text: `Discard ${state.proposalName}`,
            onClick: async () => {
              try {
                await apiFetch("/api/proposals/discard", {
                  method: "POST",
                  body: { proposal_name: state.proposalName },
                });
                state.proposalName = "";
                state.proposalText = "";
                state.speculation = null;
                await loadSnapshot(true);
                setNotice("ok", "Staged proposal discarded.");
              } catch (err) {
                setNotice("warn", err.message);
              }
            },
          })
        : null,
    ]);
    container.appendChild(footerActions);
    return container;
  }

  async function decideComparison(name, verdict, rationale) {
    await apiFetch("/api/comparisons/decide", {
      method: "POST",
      body: { name, verdict, rationale },
    });
    await loadSnapshot(true);
    setNotice("ok", `Recorded decision (${verdict}) for comparison ${name}.`);
  }

  function formatCompactVal(v) {
    if (typeof v === "string") return v;
    return JSON.stringify(v);
  }

  function renderComparisonCard(cmp) {
    const status = cmp.review_status || "pending";
    const buckets = Array.isArray(cmp.buckets) ? cmp.buckets : [];
    const parts = [
      `${cmp.matched_cases}/${cmp.total_cases} matched`,
      plural(cmp.mismatched_cases || 0, "mismatch", "mismatches"),
    ];
    if ((cmp.fallback_count || 0) > 0) {
      parts.push(`${cmp.fallback_count} deferred to fallback`);
    }
    if ((cmp.baseline_median_ms || 0) > 0 || (cmp.candidate_median_ms || 0) > 0) {
      parts.push(`median latency ${cmp.baseline_median_ms} ms to ${cmp.candidate_median_ms} ms`);
    }

    const statusCls = status === "approved" || status === "accepted"
      ? "status-ok"
      : status === "flagged_bug"
      ? "status-warn"
      : "status-muted";
    const statusLabel = status === "approved"
      ? "Swap approved"
      : status === "accepted"
      ? "Change accepted"
      : status === "flagged_bug"
      ? "Flagged as bug"
      : "Pending review";

    const card = el("article", { class: "sheet" }, [
      el("div", { class: "item-top" }, [
        el("div", null, [
          el("h3", { text: cmp.name || "Shadow comparison" }),
          el("p", { class: "item-sub", text: parts.join(" · ") }),
        ]),
        el("span", { class: statusCls, text: statusLabel }),
      ]),
      el("p", {
        class: "item-sub",
        text: `Baseline: ${cmp.baseline || ""} · Candidate: ${cmp.candidate || ""}`,
      }),
    ]);

    buckets.forEach((b) => {
      card.appendChild(
        el("div", { class: "section-block" }, [
          el("div", { class: "item-top" }, [
            el("h3", { text: `${b.endpoint} · ${b.path} (${b.kind})` }),
            el("span", { class: "item-sub", text: plural(b.count, "request", "requests") }),
          ]),
          b.example_request
            ? el("div", { class: "inset-band" }, [
                el("span", { class: "inset-label", text: "Example request" }),
                el("p", { text: b.example_request }),
              ])
            : null,
          el("div", { class: "diff-grid" }, [
            el("div", { class: "diff-col" }, [
              el("span", { class: "inset-label", text: "Baseline" }),
              el("p", { text: formatCompactVal(b.baseline_value) }),
            ]),
            el("div", { class: "diff-col" }, [
              el("span", { class: "inset-label", text: "Candidate" }),
              el("p", { text: formatCompactVal(b.candidate_value) }),
            ]),
          ]),
        ]),
      );
    });

    if (cmp.review_rationale) {
      card.appendChild(el("p", { class: "item-sub", text: `Recorded note: ${cmp.review_rationale}` }));
    }

    if (status === "pending") {
      const rInput = el("input", {
        type: "text",
        placeholder:
          (cmp.mismatched_cases || 0) === 0
            ? "Why this rewrite is ready to switch over"
            : "Explain why this difference is intentional or a bug",
      });
      const primaryVerdict = (cmp.mismatched_cases || 0) === 0 ? "approve_swap" : "accept_change";
      const primaryLabel = (cmp.mismatched_cases || 0) === 0
        ? "Approve swap"
        : "Accept difference as decision";
      const primaryBtn = el("button", {
        type: "button",
        class: "btn-primary",
        text: primaryLabel,
        onClick: async () => {
          const rationale = rInput.value.trim();
          if (!rationale) {
            setNotice("warn", "Add a brief rationale before recording this verdict.");
            rInput.focus();
            return;
          }
          primaryBtn.disabled = true;
          try {
            await decideComparison(cmp.name, primaryVerdict, rationale);
          } catch (err) {
            setNotice("warn", err.message);
          } finally {
            primaryBtn.disabled = false;
          }
        },
      });
      const flagBtn = (cmp.mismatched_cases || 0) > 0
        ? el("button", {
            type: "button",
            class: "link-action is-warn",
            text: "Flag as bug",
            onClick: async () => {
              const rationale = rInput.value.trim() || "Candidate diverged from baseline";
              try {
                await decideComparison(cmp.name, "flag_bug", rationale);
              } catch (err) {
                setNotice("warn", err.message);
              }
            },
          })
        : null;
      card.appendChild(
        el("div", { class: "form-row" }, [
          el("label", { class: "field-label" }, [
            el("span", { text: "Decision rationale" }),
            rInput,
          ]),
          primaryBtn,
          flagBtn,
        ]),
      );
    }
    return card;
  }

  function renderProposals(root) {
    const snap = state.snapshot;
    const staged = snap.proposals || [];
    const comparisons = snap.comparisons || [];
    const pendingWorld =
      snap.world && snap.world.review && Array.isArray(snap.world.review.items)
        ? snap.world.review.items
        : [];

    root.appendChild(
      el("div", { class: "page-head" }, [
        el("div", null, [
          el("h1", { text: "Proposal review" }),
          el("p", {
            class: "page-summary",
            text: "Inspect shadow comparisons and preview candidate memory changes in an isolated read-only savepoint before anything switches over.",
          }),
        ]),
      ]),
    );

    if (comparisons.length > 0) {
      const cmpSec = el("section", { class: "section-block" }, [
        el("h2", { text: "Shadow copy-and-compare results" }),
      ]);
      const list = el("div", { class: "sheet-list" });
      comparisons.forEach((c) => list.appendChild(renderComparisonCard(c)));
      cmpSec.appendChild(list);
      root.appendChild(cmpSec);
    }

    const formSheet = el("section", { class: "sheet" });
    if (staged.length > 0) {
      const stagedRow = el("div", { class: "staged-list" });
      staged.forEach((p) => {
        stagedRow.appendChild(
          el("button", {
            type: "button",
            class: state.proposalName === p.name ? "staged-choice is-active" : "staged-choice",
            text: `${p.name} (${p.event_count})`,
            onClick: () => {
              state.proposalName = p.name;
              state.proposalText = p.events_json;
              runSpeculation(p.events_json);
            },
          }),
        );
      });
      formSheet.appendChild(el("h2", { text: "Staged agent proposals" }));
      formSheet.appendChild(stagedRow);
    } else {
      formSheet.appendChild(el("h2", { text: "Preview candidate events" }));
    }

    const textarea = el("textarea", {
      placeholder:
        '{"op":"supersede","old_id":"dec_old","new_id":"dec_new","kind":"decision","authority":"authorized","rationale":"...","payload":{"title":"...","choice":"..."}}',
      onInput: (ev) => {
        state.proposalText = ev.target.value;
      },
    });
    textarea.value = state.proposalText;

    const previewBtn = el("button", {
      type: "button",
      class: "btn-primary",
      text: "Preview impact",
      onClick: () => {
        if (!state.proposalText.trim()) {
          setNotice("warn", "Select a staged proposal or paste candidate JSONL events first.");
          return;
        }
        runSpeculation(state.proposalText);
      },
    });

    formSheet.appendChild(
      el("label", { class: "field-label" }, [
        el("span", { text: "Candidate FactEvent JSON or JSONL" }),
        textarea,
      ]),
    );
    formSheet.appendChild(el("div", { class: "controls-bar" }, [previewBtn]));
    root.appendChild(formSheet);

    if (state.speculation) {
      root.appendChild(renderSpeculationResult(state.speculation));
    }

    if (pendingWorld.length > 0) {
      const wSec = el("section", { class: "section-block" }, [
        el("h2", { text: "Pending provisional world obligations" }),
      ]);
      const list = el("div", { class: "ruled-list" });
      pendingWorld.forEach((ob) => {
        const trace = ob.detail && Array.isArray(ob.detail.causal_trace)
          ? ob.detail.causal_trace
          : [];
        list.appendChild(
          el("article", { class: "ruled-item" }, [
            el("div", { class: "item-top" }, [
              el("h3", { text: ob.title || ob.id }),
              el("span", {
                class: ob.candidate_passed ? "status-ok" : "status-warn",
                text: ob.candidate_passed ? "Passes candidate" : "Fails candidate",
              }),
            ]),
            ob.rationale ? el("p", { class: "item-sub", text: ob.rationale }) : null,
            trace.length > 0
              ? el("p", {
                  class: "item-sub",
                  text: `Causal trace (${trace.length} ${trace.length === 1 ? "step" : "steps"}): ${JSON.stringify(trace[trace.length - 1].output)}`,
                })
              : null,
          ]),
        );
      });
      const rInput = el("input", {
        type: "text",
        placeholder: "Owner approval rationale",
      });
      const approveBtn = el("button", {
        type: "button",
        class: "btn-primary",
        text: `Approve all ${pendingWorld.length} provisional obligations`,
        onClick: async () => {
          const rationale = rInput.value.trim();
          if (!rationale) {
            setNotice("warn", "Enter an approval rationale before authorizing.");
            return;
          }
          approveBtn.disabled = true;
          try {
            await apiFetch("/api/obligations/approve", {
              method: "POST",
              body: { all_provisional: true, rationale },
            });
            await loadSnapshot(true);
            setNotice("ok", "Authorized pending provisional obligations.");
          } catch (err) {
            setNotice("warn", err.message);
          } finally {
            approveBtn.disabled = false;
          }
        },
      });
      wSec.appendChild(list);
      wSec.appendChild(
        el("div", { class: "sheet" }, [
          el("div", { class: "form-row" }, [
            el("label", { class: "field-label" }, [
              el("span", { text: "Approval rationale" }),
              rInput,
            ]),
            approveBtn,
          ]),
        ]),
      );
      root.appendChild(wSec);
    }
  }

  function renderView() {
    const root = document.getElementById("app");
    root.textContent = "";
    if (!state.snapshot) {
      root.appendChild(el("p", { class: "loading-note", text: "Waiting for repository snapshot..." }));
      return;
    }
    if (state.view === "overview") renderOverview(root);
    else if (state.view === "model") renderDataModel(root);
    else if (state.view === "decisions") renderDecisions(root);
    else if (state.view === "proposals") renderProposals(root);
  }

  async function pollHealth() {
    if (document.hidden || !state.snapshot || state.needsAdminAuth) return;
    try {
      const h = await apiFetch("/api/health");
      const curHash = state.snapshot.status ? state.snapshot.status.facts_sha256 : null;
      if (h.facts_sha256 && curHash && h.facts_sha256 !== curHash) {
        if (isUserEditing()) {
          state.pendingHash = h.facts_sha256;
          document.getElementById("update-banner").hidden = false;
        } else {
          await loadSnapshot(true);
        }
      }
    } catch (_) {
    }
  }

  function init() {
    const hash = window.location.hash.replace(/^#/, "");
    if (["overview", "model", "decisions", "proposals"].includes(hash)) {
      state.view = hash;
    }
    for (const btn of document.querySelectorAll(".nav-tab")) {
      btn.addEventListener("click", () => setView(btn.dataset.view));
      const active = btn.dataset.view === state.view;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    }
    document.getElementById("brand-link").addEventListener("click", (ev) => {
      ev.preventDefault();
      setView("overview");
    });
    document.getElementById("key-toggle").addEventListener("click", () => {
      openAuthDrawer(state.needsAdminAuth);
    });
    document.getElementById("auth-close-btn").addEventListener("click", closeAuthDrawer);
    document.getElementById("auth-clear-btn").addEventListener("click", () => {
      state.ownerToken = "";
      state.adminToken = "";
      sessionStorage.removeItem("mirage_owner_token");
      sessionStorage.removeItem("mirage_admin_token");
      document.getElementById("owner-token-input").value = "";
      document.getElementById("admin-token-input").value = "";
      updateChrome();
    });
    document.getElementById("auth-form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      state.ownerToken = document.getElementById("owner-token-input").value.trim();
      state.adminToken = document.getElementById("admin-token-input").value.trim();
      if (state.ownerToken) sessionStorage.setItem("mirage_owner_token", state.ownerToken);
      else sessionStorage.removeItem("mirage_owner_token");
      if (state.adminToken) sessionStorage.setItem("mirage_admin_token", state.adminToken);
      else sessionStorage.removeItem("mirage_admin_token");
      closeAuthDrawer();
      await loadSnapshot(false);
    });
    document.getElementById("apply-refresh-btn").addEventListener("click", () => {
      loadSnapshot(false);
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) pollHealth();
    });
    loadSnapshot(false);
    window.setInterval(pollHealth, 3000);
  }

  init();
})();
