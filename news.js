const grid = document.querySelector("#news-grid");
const statusMessage = document.querySelector("#news-status");
const more = document.querySelector("#news-more");
const dialog = document.querySelector("#news-dialog");
const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "long", timeZone: "America/Fortaleza" });
let articles = [];
let expanded = false;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function openStory(item) {
  const image = dialog.querySelector("#story-image");
  const date = dialog.querySelector("#story-date");
  image.src = item.image;
  date.dateTime = item.published;
  date.textContent = dateFormat.format(new Date(item.published));
  dialog.querySelector("#story-title").textContent = item.title;
  dialog.querySelector("#story-description").textContent = item.description;
  dialog.showModal();
}

function card(item) {
  const article = element("article", null, "news-card");
  const image = element("img", null, "news-thumb");
  image.src = item.image;
  image.loading = "lazy";
  image.alt = "";
  const title = element("h3");
  const button = element("button", item.title, "news-title-button");
  button.type = "button";
  button.addEventListener("click", () => openStory(item));
  title.append(button);
  const date = element("time", dateFormat.format(new Date(item.published)));
  date.dateTime = item.published;
  article.append(image, element("p", "COMADESMA Maranguape", "news-category"), title, element("p", item.description, "news-summary"), date);
  return article;
}

function render() {
  grid.replaceChildren(...(expanded ? articles : articles.slice(0, 4)).map(card));
  more.hidden = articles.length <= 4;
  more.setAttribute("aria-expanded", String(expanded));
  more.firstChild.nodeValue = expanded ? "Mostrar menos " : "Todas as notícias ";
}

more.addEventListener("click", () => {
  expanded = !expanded;
  render();
});

async function loadNews() {
  try {
    if (location.protocol === "file:") throw new Error("static");
    const response = await fetch("/api/news");
    if (!response.ok) throw new Error("load");
    articles = await response.json();
    statusMessage.hidden = articles.length > 0;
    statusMessage.textContent = "Ainda não há notícias publicadas.";
    render();
  } catch {
    statusMessage.hidden = false;
    statusMessage.textContent = location.protocol === "file:"
      ? "Inicie o servidor local para carregar as notícias."
      : "Não foi possível carregar as notícias. Recarregue a página para tentar de novo.";
  }
}

loadNews();
