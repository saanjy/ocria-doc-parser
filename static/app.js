const form = document.getElementById('parse-form');
const statusEl = document.getElementById('status');
const resultsEl = document.getElementById('results');
const pagesEl = document.getElementById('pages');
const metaEl = document.getElementById('result-meta');
const button = document.getElementById('parse-button');

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const file = document.getElementById('file').files[0];
  if (!file) return;
  const tier = document.querySelector('input[name="tier"]:checked').value;
  const data = new FormData();
  data.append('file', file);
  data.append('tier', tier);

  button.disabled = true;
  setStatus(`Parsing ${file.name} with OCRia-1.7 (${tier})... this can take a minute.`);
  resultsEl.hidden = true;
  try {
    const response = await fetch('/api/parse', { method: 'POST', body: data });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || response.statusText);
    showResults(result);
    setStatus(`Done - job ${result.job_id}.`);
  } catch (error) {
    setStatus(`Error: ${error.message}`, true);
  } finally {
    button.disabled = false;
  }
});

function setStatus(message, isError = false) {
  statusEl.hidden = false;
  statusEl.textContent = message;
  statusEl.classList.toggle('error', isError);
}

function showResults(result) {
  metaEl.textContent = [
    `Job ${result.job_id}`,
    result.tier ? `tier: ${result.tier}` : null,
    result.credits != null ? `credits: ${result.credits}` : null,
    `${result.pages.length} page(s)`,
  ].filter(Boolean).join(' · ');
  pagesEl.replaceChildren();
  for (const page of result.pages) {
    pagesEl.appendChild(pageCard(page));
  }
  resultsEl.hidden = false;
}

function pageCard(page) {
  const card = document.createElement('article');
  card.className = 'card page-card';

  const title = document.createElement('h3');
  title.textContent = `Page ${page.page_number}`;
  card.appendChild(title);

  const body = document.createElement('div');
  body.className = 'page-body';

  if (page.image_url && page.width && page.height) {
    body.appendChild(pageVisual(page));
  }
  const markdown = document.createElement('div');
  markdown.className = 'markdown';
  markdown.appendChild(markdownNode(page.markdown));
  body.appendChild(markdown);
  card.appendChild(body);

  if (page.items.length) {
    card.appendChild(itemChips(page));
  }
  return card;
}

function pageVisual(page) {
  const wrapper = document.createElement('div');
  wrapper.className = 'page-visual';

  const image = document.createElement('img');
  image.src = page.image_url;
  image.alt = `Rendered page ${page.page_number}`;
  wrapper.appendChild(image);

  page.items.forEach((item, itemIndex) => {
    for (const box of item.boxes) {
      const overlay = document.createElement('div');
      overlay.className = `bbox type-${item.type}`;
      overlay.style.cssText = boxStyle(box, page);
      overlay.title = `${item.type}: ${(item.md || '').slice(0, 120)}`;
      overlay.dataset.item = itemIndex;
      wrapper.appendChild(overlay);
    }
  });
  return wrapper;
}

function boxStyle(box, page) {
  const left = (box.x / page.width) * 100;
  const top = (box.y / page.height) * 100;
  const width = (box.w / page.width) * 100;
  const height = (box.h / page.height) * 100;
  return `left:${left}%;top:${top}%;width:${width}%;height:${height}%;transform:rotate(${box.r || 0}deg)`;
}

function itemChips(page) {
  const list = document.createElement('div');
  list.className = 'chips';
  page.items.forEach((item, itemIndex) => {
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = `chip type-${item.type}`;
    chip.textContent = `${itemIndex + 1}. ${item.type}`;
    chip.title = (item.md || '').slice(0, 200);
    chip.addEventListener('click', () => {
      const card = list.closest('.page-card');
      const wasActive = chip.classList.contains('active');
      card.querySelectorAll('.chip').forEach((c) => c.classList.remove('active'));
      card.querySelectorAll('.bbox').forEach((b) => b.classList.remove('active'));
      if (!wasActive) {
        chip.classList.add('active');
        card.querySelectorAll('.bbox').forEach((b) => {
          b.classList.toggle('active', Number(b.dataset.item) === itemIndex);
        });
      }
    });
    list.appendChild(chip);
  });
  return list;
}

function markdownNode(md) {
  if (window.marked && window.DOMPurify) {
    const template = document.createElement('template');
    template.innerHTML = DOMPurify.sanitize(marked.parse(md || ''));
    return template.content;
  }
  const pre = document.createElement('pre');
  pre.textContent = md || '';
  return pre;
}
