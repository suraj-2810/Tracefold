"use strict";
(() => {
  const panel = $("studio"),
    runtime = $("runtime"),
    port = $("port"),
    model = $("model"),
    task = $("task"),
    connect = $("connectModel"),
    generate = $("generate"),
    preview = $("draftPreview"),
    status = $("studioStatus");

  const open = document.createElement("button");
  open.id = "openStudio";
  open.dataset.studio = "";
  open.className = "save";
  open.textContent = "Local model";
  $("print").before(open);
  open.onclick = () => panel.showModal();
  $("closeStudio").onclick = () => panel.close();

  function message(text, error = false) {
    status.textContent = text;
    status.classList.toggle("error", error);
    if (error) status.scrollIntoView({ block: "nearest" });
  }
  function discard() {
    preview.hidden = true;
    $("draftText").textContent = "";
  }
  function disconnect() {
    discard();
    model.replaceChildren();
    $("modelOptions").hidden = true;
    message("Connect to list available models.");
  }
  runtime.onchange = () => {
    port.value = runtime.value === "ollama" ? 11434 : 1234;
    disconnect();
  };
  port.oninput = disconnect;
  task.onchange = model.onchange = discard;

  async function request(path, extra, success) {
    const controls = [runtime, port, model, task, connect, generate];
    controls.forEach((element) => (element.disabled = true));
    try {
      const response = await fetch(path, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Tracefold": "studio",
        },
        body: JSON.stringify({
          runtime: runtime.value,
          port: port.valueAsNumber,
          ...extra,
        }),
      });
      const result = await response.json();
      if (!response.ok) {
        message(
          result.error || "Session expired. Reopen the URL in your terminal.",
          true,
        );
        return;
      }
      success(result);
    } catch {
      message(
        "Cannot reach Tracefold. Check that studio.py is still running.",
        true,
      );
    } finally {
      generate.textContent = "Generate draft";
      controls.forEach((element) => (element.disabled = false));
    }
  }

  connect.onclick = () => {
    disconnect();
    if (!port.reportValidity()) return;
    message("Looking for models…");
    request("models", {}, ({ models, stats }) => {
      for (const name of models) model.add(new Option(name, name));
      $("stats").textContent = JSON.stringify(stats, null, 2);
      $("modelOptions").hidden = false;
      message(
        "Connected · " +
          models.length +
          (models.length === 1 ? " model" : " models"),
      );
      model.focus();
    });
  };
  generate.onclick = () => {
    discard();
    message("Waiting for the selected model…");
    generate.textContent = "Generating…";
    request("draft", { model: model.value, task: task.value }, ({ text }) => {
      $("draftText").textContent = text;
      preview.hidden = false;
      message("Draft ready for review.");
      preview.scrollIntoView({ block: "nearest" });
    });
  };
  function apply(draft) {
    if (draft) db.modelDraft = draft;
    else delete db.modelDraft;
    $("removeDraft").hidden = !draft;
    $("includeDraft").textContent = draft
      ? "Replace in report"
      : "Include in report";
    discard();
    panel.close();
    dirty = true;
    $("save").innerHTML = "Save review • <span>↓</span>";
    show("Report");
    notify("Report updated. Save a copy to keep your changes.");
  }
  $("includeDraft").onclick = () =>
    apply({ model: model.value, text: $("draftText").textContent });
  $("discardDraft").onclick = () => {
    discard();
    message("Draft discarded.");
  };
  $("removeDraft").onclick = () => apply(null);
})();
