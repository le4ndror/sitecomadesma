const $ = selector => document.querySelector(selector);
const login = $("#login-panel");
const dashboard = $("#dashboard");
const loginForm = $("#login-form");
const form = $("#news-form");
const fileInput = form.elements.image;
const preview = $("#image-preview");
const list = $("#admin-list");
const save = $("#save-news");
const cancel = $("#cancel-edit");
let editing = null;
let previewUrl = null;

function notice(text, error = false) {
  const status = $(dashboard.hidden ? "#admin-status" : "#dashboard-status");
  status.textContent = text;
  status.classList.toggle("error", error);
}

async function api(path, method = "GET", data) {
  const response = await fetch(`/api/${path}`, {
    method,
    headers: method === "GET" ? {} : { "X-Comadesma-Request": "1", "Content-Type": "application/json" },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error || "Não foi possível concluir a solicitação.");
    if (response.status === 401 && path !== "login") {
      showDashboard(false);
      notice("Sua sessão terminou. Entre novamente para continuar.", true);
    }
    throw error;
  }
  return result;
}

function displayImage(url) {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = url?.startsWith("blob:") ? url : null;
  preview.hidden = !url;
  if (url) preview.src = url;
  else preview.removeAttribute("src");
}

function resetEditor() {
  editing = null;
  form.reset();
  fileInput.required = true;
  fileInput.setCustomValidity("");
  displayImage(null);
  cancel.hidden = true;
  $("#form-heading").textContent = "Nova notícia";
  $("#image-hint").textContent = "JPG, PNG ou WebP · até 5 MB";
  save.textContent = "Publicar notícia";
}

function showDashboard(authenticated) {
  notice("");
  login.hidden = authenticated;
  dashboard.hidden = !authenticated;
  loginForm.hidden = false;
  if (!authenticated) {
    list.replaceChildren();
    resetEditor();
  }
}

function edit(item) {
  resetEditor();
  editing = item;
  form.elements.title.value = item.title;
  form.elements.description.value = item.description;
  fileInput.required = false;
  displayImage(item.image);
  cancel.hidden = false;
  $("#form-heading").textContent = "Editar notícia";
  $("#image-hint").textContent = "Deixe em branco para manter a imagem atual.";
  save.textContent = "Salvar alterações";
  form.elements.title.focus();
}

function action(label, handler) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button button--outline";
  button.textContent = label;
  button.addEventListener("click", handler);
  return button;
}

async function remove(item, button) {
  if (!window.confirm(`Excluir a notícia “${item.title}”?`)) return;
  button.disabled = true;
  try {
    await api(`news/${item.id}`, "DELETE");
    if (editing?.id === item.id) resetEditor();
    await loadList();
    notice("Notícia excluída.");
  } catch (error) {
    notice(error.message, true);
  } finally {
    button.disabled = false;
  }
}

async function loadList() {
  const items = await api("news");
  if (!items.length) {
    const empty = document.createElement("li");
    empty.className = "admin-list-empty";
    empty.textContent = "As notícias que você publicar aparecerão aqui.";
    list.replaceChildren(empty);
    return;
  }
  list.replaceChildren(...items.map(item => {
    const row = document.createElement("li");
    const thumb = document.createElement("img");
    thumb.className = "admin-list-thumb";
    thumb.src = item.image;
    thumb.alt = "";
    thumb.loading = "lazy";
    const content = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = item.title;
    const actions = document.createElement("div");
    actions.className = "admin-actions";
    actions.append(action("Editar", () => edit(item)), action("Excluir", event => remove(item, event.currentTarget)));
    content.append(title, actions);
    row.append(thumb, content);
    return row;
  }));
}

loginForm.addEventListener("submit", async event => {
  event.preventDefault();
  const submit = loginForm.querySelector("button");
  submit.disabled = true;
  try {
    await api("login", "POST", Object.fromEntries(new FormData(loginForm)));
    loginForm.reset();
    showDashboard(true);
    notice("");
    form.elements.title.focus();
    await loadList();
  } catch (error) {
    notice(error.message, true);
  } finally {
    submit.disabled = false;
  }
});

$("#logout").addEventListener("click", async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await api("logout", "POST");
    showDashboard(false);
    notice("Você saiu do painel.");
    loginForm.elements.username.focus();
  } catch (error) {
    notice(error.message, true);
  } finally {
    button.disabled = false;
  }
});

fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  const valid = !file || (file.size <= 5 * 1024 * 1024 && ["image/jpeg", "image/png", "image/webp"].includes(file.type));
  fileInput.setCustomValidity(valid ? "" : "Escolha uma imagem JPG, PNG ou WebP de até 5 MB.");
  displayImage(file && valid ? URL.createObjectURL(file) : editing?.image);
  if (!valid) fileInput.reportValidity();
});

function encodeImage(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",", 2)[1]);
    reader.onerror = () => reject(new Error("Não foi possível ler a imagem."));
    reader.readAsDataURL(file);
  });
}

cancel.addEventListener("click", () => {
  resetEditor();
  form.elements.title.focus();
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  const item = editing;
  const { title, description } = Object.fromEntries(new FormData(form));
  const file = fileInput.files[0];
  save.disabled = true;
  try {
    const data = { title, description };
    if (file) data.image = await encodeImage(file);
    await api(item ? `news/${item.id}` : "news", item ? "PUT" : "POST", data);
    resetEditor();
    await loadList();
    notice(item ? "Alterações salvas." : "Notícia publicada no site.");
  } catch (error) {
    notice(error.message, true);
  } finally {
    save.disabled = false;
  }
});

async function initialize() {
  if (location.protocol === "file:") {
    notice("Inicie o servidor local para acessar o painel. Veja as instruções no README da pasta.", true);
    return;
  }
  try {
    const { authenticated } = await api("session");
    showDashboard(authenticated);
    if (authenticated) await loadList();
  } catch {
    notice("Não foi possível conectar ao servidor. Recarregue a página para tentar novamente.", true);
  }
}

initialize();
