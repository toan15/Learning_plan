function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function protectMathBlocks(text) {
  const mathTokens = [];
  const store = (raw) => {
    const idx = mathTokens.length;
    mathTokens.push(raw);
    return `@@KATEX_TOKEN_${idx}@@`;
  };

  let protectedText = String(text ?? '');
  protectedText = protectedText.replace(/\$\$[\s\S]+?\$\$/g, store);
  protectedText = protectedText.replace(/\\\[[\s\S]+?\\\]/g, store);
  protectedText = protectedText.replace(/\\\([\s\S]+?\\\)/g, store);
  protectedText = protectedText.replace(/(?<!\$)\$(?!\s)([^\n$]+?)(?<!\s)\$(?!\$)/g, store);

  return { protectedText, mathTokens };
}

function restoreMathBlocks(html, mathTokens) {
  return html.replace(/@@KATEX_TOKEN_(\d+)@@/g, (_, idx) => {
    return escapeHtml(mathTokens[Number(idx)] ?? '');
  });
}

function injectCitationButtons(html, segmentMap) {
  return html.replace(/\[(S\d+)\]/gi, (_, rawCode) => {
    const code = rawCode.toUpperCase();
    const seg = segmentMap[code];
    if (!seg) {
      return '';
    }
    const label = `${seg.location_label} · ${code}`;
    const tip = seg.heading ? `${seg.location_label} — ${seg.heading}` : seg.location_label;
    return `<button type="button" class="citation-pill" data-segment="${escapeHtml(code)}" title="${escapeHtml(tip)}">📎 ${escapeHtml(label)}</button>`;
  });
}

export function renderRichText(targetEl, markdownText, segmentMap = {}) {
  const raw = String(markdownText ?? '');
  const { protectedText, mathTokens } = protectMathBlocks(raw);

  let html;
  if (window.marked) {
    html = window.marked.parse(protectedText, { breaks: true, gfm: true });
  } else {
    html = `<p>${escapeHtml(protectedText).replace(/\n/g, '<br>')}</p>`;
  }

  if (window.DOMPurify) {
    html = window.DOMPurify.sanitize(html);
  }

  html = restoreMathBlocks(html, mathTokens);
  html = injectCitationButtons(html, segmentMap);
  targetEl.innerHTML = html;

  if (window.renderMathInElement) {
    try {
      window.renderMathInElement(targetEl, {
        delimiters: [
          { left: '$$', right: '$$', display: true },
          { left: '$', right: '$', display: false },
          { left: '\\[', right: '\\]', display: true },
          { left: '\\(', right: '\\)', display: false },
        ],
        throwOnError: false,
      });
    } catch {
      // Keep raw LaTeX text if KaTeX fails on malformed input
    }
  }
}

export function createCitationPill(cite) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'citation-pill';
  btn.dataset.segment = cite.segment_code;
  btn.title = cite.heading ? `${cite.location_label} — ${cite.heading}` : cite.location_label;
  btn.textContent = `📎 ${cite.location_label} · ${cite.segment_code}`;
  return btn;
}

export { escapeHtml };
