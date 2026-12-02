import { api } from './api.js';
import { createCitationPill, renderRichText } from './renderer.js';

const state = {
  documents: [],
  activeDocId: null,
  course: null,
  segments: [],
  segmentMap: {},
  lessonsFlat: [],
  activeLesson: null,
  sourceFilter: 'lesson', // 'lesson' | 'all'
  sourceQuery: '',
  pollTimer: null,
  theme: localStorage.getItem('docututor-theme') || 'light',
};

const els = {
  viewLibrary: document.getElementById('view-library'),
  viewWorkspace: document.getElementById('view-workspace'),
  topbarBadge: document.getElementById('topbar-course-badge'),
  apiStatusPill: document.getElementById('api-status-pill'),
  apiStatusText: document.getElementById('api-status-text'),
  btnHome: document.getElementById('btn-home'),
  btnToggleSource: document.getElementById('btn-toggle-source'),
  btnTheme: document.getElementById('btn-theme'),
  btnOpenSettings: document.getElementById('btn-open-settings'),
  dropzone: document.getElementById('dropzone'),
  fileInput: document.getElementById('file-input'),
  btnChooseFile: document.getElementById('btn-choose-file'),
  btnRefreshDocs: document.getElementById('btn-refresh-docs'),
  documentsGrid: document.getElementById('documents-grid'),
  btnBackLibrary: document.getElementById('btn-back-library'),
  courseProgressLabel: document.getElementById('course-progress-label'),
  courseProgressFill: document.getElementById('course-progress-fill'),
  courseTitle: document.getElementById('course-title'),
  courseOverview: document.getElementById('course-overview'),
  syllabusTree: document.getElementById('syllabus-tree'),
  lessonEmptyState: document.getElementById('lesson-empty-state'),
  lessonContainer: document.getElementById('lesson-container'),
  lessonModuleBadge: document.getElementById('lesson-module-badge'),
  lessonStatusBadge: document.getElementById('lesson-status-badge'),
  selectTeachingStyle: document.getElementById('select-teaching-style'),
  btnRegenerateLesson: document.getElementById('btn-regenerate-lesson'),
  btnToggleComplete: document.getElementById('btn-toggle-complete'),
  lessonTitle: document.getElementById('lesson-title'),
  lessonGoal: document.getElementById('lesson-goal'),
  lessonAssignedSources: document.getElementById('lesson-assigned-sources'),
  lessonLoading: document.getElementById('lesson-loading'),
  lessonError: document.getElementById('lesson-error'),
  lessonBody: document.getElementById('lesson-body'),
  lessonQaSection: document.getElementById('lesson-qa-section'),
  qaMessages: document.getElementById('qa-messages'),
  qaForm: document.getElementById('qa-form'),
  qaInput: document.getElementById('qa-input'),
  btnQaSend: document.getElementById('btn-qa-send'),
  btnPrevLesson: document.getElementById('btn-prev-lesson'),
  btnNextLesson: document.getElementById('btn-next-lesson'),
  sourceCountLabel: document.getElementById('source-count-label'),
  filterLessonSegments: document.getElementById('filter-lesson-segments'),
  filterAllSegments: document.getElementById('filter-all-segments'),
  sourceSearchInput: document.getElementById('source-search-input'),
  sourceSegmentsList: document.getElementById('source-segments-list'),
  settingsModal: document.getElementById('settings-modal'),
  btnCloseSettings: document.getElementById('btn-close-settings'),
  settingsForm: document.getElementById('settings-form'),
  inputApiKey: document.getElementById('input-api-key'),
  currentKeyHint: document.getElementById('current-key-hint'),
  selectModel: document.getElementById('select-model'),
  selectDefaultStyle: document.getElementById('select-default-style'),
  selectDefaultLang: document.getElementById('select-default-lang'),
  settingsTestResult: document.getElementById('settings-test-result'),
  btnTestGemini: document.getElementById('btn-test-gemini'),
  toastContainer: document.getElementById('toast-container'),
};

function showToast(message, type = 'info') {
  const div = document.createElement('div');
  div.className = `toast ${type === 'error' ? 'toast-error' : type === 'success' ? 'toast-success' : ''}`;
  div.textContent = message;
  els.toastContainer.appendChild(div);
  setTimeout(() => div.remove(), 4200);
}

function applyTheme(theme) {
  state.theme = theme;
  document.documentElement.setAttribute('data-theme', theme);
  localStorage.setItem('docututor-theme', theme);
  els.btnTheme.textContent = theme === 'dark' ? '☀️ Sáng' : '🌙 Tối';
}

function formatBytes(bytes) {
  if (!bytes) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  let idx = 0;
  let val = bytes;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx += 1;
  }
  return `${val.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

async function refreshSettingsBadge() {
  try {
    const s = await api.getSettings();
    if (s.has_api_key) {
      els.apiStatusPill.className = 'status-pill status-ok';
      els.apiStatusText.textContent = `Gemini sẵn sàng (${s.gemini_model})`;
    } else {
      els.apiStatusPill.className = 'status-pill status-warn';
      els.apiStatusText.textContent = 'Chưa có API Key';
    }
    return s;
  } catch {
    els.apiStatusPill.className = 'status-pill status-warn';
    els.apiStatusText.textContent = 'Lỗi kết nối';
    return null;
  }
}

function switchView(mode) {
  if (mode === 'workspace') {
    els.viewLibrary.classList.add('hidden');
    els.viewWorkspace.classList.remove('hidden');
    els.btnToggleSource.classList.remove('hidden');
    els.topbarBadge.classList.remove('hidden');
  } else {
    els.viewWorkspace.classList.add('hidden');
    els.viewLibrary.classList.remove('hidden');
    els.btnToggleSource.classList.add('hidden');
    els.topbarBadge.classList.add('hidden');
    state.activeDocId = null;
    state.activeLesson = null;
  }
}

// ============================================================
// Library & Upload
// ============================================================

async function loadDocuments() {
  try {
    const docs = await api.listDocuments();
    state.documents = docs;
    renderDocumentsGrid();

    const hasProcessing = docs.some((d) => d.status === 'processing');
    if (hasProcessing && !state.pollTimer) {
      state.pollTimer = setInterval(loadDocuments, 2500);
    } else if (!hasProcessing && state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  } catch (err) {
    showToast(err.message, 'error');
  }
}

function renderDocumentsGrid() {
  els.documentsGrid.innerHTML = '';
  if (!state.documents.length) {
    els.documentsGrid.innerHTML = `
      <div class="empty-state" style="grid-column: 1 / -1;">
        <p>Chưa có tài liệu nào. Hãy tải lên file PDF, Word, PowerPoint, Markdown hoặc Ảnh ở trên để bắt đầu học.</p>
      </div>`;
    return;
  }

  for (const doc of state.documents) {
    const card = document.createElement('article');
    card.className = 'doc-card';

    const statusBadgeClass =
      doc.status === 'ready' ? 'badge-success' : doc.status === 'error' ? 'badge-error' : 'badge-warn';
    const statusText =
      doc.status === 'ready' ? 'Sẵn sàng' : doc.status === 'error' ? 'Lỗi xử lý' : 'Đang phân tích...';

    const top = document.createElement('div');
    top.className = 'doc-card-top';
    const titleWrap = document.createElement('div');
    const h3 = document.createElement('h3');
    h3.className = 'doc-title';
    h3.textContent = doc.course_title || doc.filename;
    const fname = document.createElement('div');
    fname.className = 'doc-filename';
    fname.textContent = `${doc.filename} · ${formatBytes(doc.file_size_bytes)}`;
    titleWrap.append(h3, fname);

    const badge = document.createElement('span');
    badge.className = `badge ${statusBadgeClass}`;
    badge.textContent = statusText;
    top.append(titleWrap, badge);

    const meta = document.createElement('div');
    meta.className = 'small muted';
    if (doc.status === 'ready') {
      meta.textContent = `${doc.total_segments} đoạn nguồn` +
        (doc.ocr_pages_count ? ` (${doc.ocr_pages_count} trang OCR)` : '') +
        ` · ${doc.completed_lessons}/${doc.total_lessons} bài xong`;
    } else {
      meta.textContent = doc.status_message || 'Đang xử lý...';
    }

    card.append(top, meta);

    if (doc.status === 'ready') {
      const bar = document.createElement('div');
      bar.className = 'progress-bar';
      const fill = document.createElement('div');
      fill.className = 'progress-fill';
      fill.style.width = `${doc.progress_percent}%`;
      bar.appendChild(fill);
      card.appendChild(bar);
    }

    const actions = document.createElement('div');
    actions.className = 'doc-card-actions';

    const openBtn = document.createElement('button');
    openBtn.type = 'button';
    openBtn.className = 'btn btn-primary btn-sm';
    openBtn.textContent = doc.status === 'ready' ? 'Vào học →' : 'Đang xử lý...';
    openBtn.disabled = doc.status !== 'ready';
    openBtn.addEventListener('click', () => openDocumentWorkspace(doc.id));

    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'btn btn-danger-ghost btn-sm';
    delBtn.textContent = 'Xóa';
    delBtn.addEventListener('click', async () => {
      if (!confirm(`Xóa tài liệu "${doc.filename}" và toàn bộ tiến độ học?`)) return;
      try {
        await api.deleteDocument(doc.id);
        showToast('Đã xóa tài liệu.', 'success');
        await loadDocuments();
      } catch (err) {
        showToast(err.message, 'error');
      }
    });

    actions.append(openBtn, delBtn);
    card.appendChild(actions);
    els.documentsGrid.appendChild(card);
  }
}

async function handleFileUpload(file) {
  if (!file) return;
  try {
    showToast(`Đang tải lên "${file.name}"...`);
    await api.uploadDocument(file);
    showToast('Đã tải lên! Hệ thống đang phân tích và lập lộ trình.', 'success');
    await loadDocuments();
  } catch (err) {
    showToast(err.message, 'error');
    if (err.message.includes('GEMINI_API_KEY')) {
      openSettingsModal();
    }
  } finally {
    els.fileInput.value = '';
  }
}

// ============================================================
// Workspace: Syllabus + Lesson + Source Inspector
// ============================================================

async function openDocumentWorkspace(docId) {
  try {
    const [course, segments] = await Promise.all([
      api.getCourse(docId),
      api.getSegments(docId),
    ]);
    state.activeDocId = docId;
    state.course = course;
    state.segments = segments;
    state.segmentMap = {};
    for (const seg of segments) {
      state.segmentMap[seg.segment_code] = seg;
    }

    state.lessonsFlat = [];
    for (const mod of course.modules) {
      for (const les of mod.lessons) {
        state.lessonsFlat.push(les);
      }
    }

    els.topbarBadge.textContent = course.title;
    switchView('workspace');
    renderCourseHeader();
    renderSyllabusTree();
    renderSourceSegments();

    // Auto-select first incomplete lesson or first lesson
    const firstTarget =
      state.lessonsFlat.find((l) => !l.is_completed) || state.lessonsFlat[0];
    if (firstTarget) {
      await selectLesson(firstTarget.id);
    }
  } catch (err) {
    showToast(err.message, 'error');
  }
}

function renderCourseHeader() {
  const c = state.course;
  if (!c) return;
  els.courseTitle.textContent = c.title;
  els.courseOverview.textContent = c.overview;
  els.courseProgressLabel.textContent = `${c.completed_lessons}/${c.total_lessons} bài (${c.progress_percent}%)`;
  els.courseProgressFill.style.width = `${c.progress_percent}%`;
}

function renderSyllabusTree() {
  els.syllabusTree.innerHTML = '';
  const c = state.course;
  if (!c) return;

  for (const mod of c.modules) {
    const group = document.createElement('div');
    const title = document.createElement('div');
    title.className = 'module-group-title';
    title.textContent = `Chương ${mod.module_index}: ${mod.module_title}`;
    group.appendChild(title);

    for (const les of mod.lessons) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'lesson-nav-btn';
      if (state.activeLesson && state.activeLesson.id === les.id) {
        btn.classList.add('active');
      }
      const icon = les.is_completed ? '✅' : les.status === 'ready' ? '📖' : '○';
      btn.innerHTML = `<span class="lesson-nav-icon">${icon}</span>`;
      const textSpan = document.createElement('span');
      textSpan.textContent = `${les.module_index}.${les.lesson_index} ${les.title}`;
      btn.appendChild(textSpan);
      btn.addEventListener('click', () => selectLesson(les.id));
      group.appendChild(btn);
    }

    els.syllabusTree.appendChild(group);
  }
}

async function selectLesson(lessonId) {
  els.lessonEmptyState.classList.add('hidden');
  els.lessonContainer.classList.remove('hidden');
  els.lessonError.classList.add('hidden');

  try {
    let lesson = await api.getLesson(lessonId);
    state.activeLesson = lesson;
    renderSyllabusTree();
    renderLessonMeta(lesson);
    renderSourceSegments();

    if (lesson.status !== 'ready' || !lesson.content) {
      await runLessonGeneration(lesson.id, lesson.teaching_style, false);
    } else {
      renderLessonBody(lesson);
      renderLessonQA(lesson.qa_messages);
    }
  } catch (err) {
    els.lessonLoading.classList.add('hidden');
    els.lessonError.textContent = err.message;
    els.lessonError.classList.remove('hidden');
  }
}

async function runLessonGeneration(lessonId, style, forceRegenerate) {
  els.lessonLoading.classList.remove('hidden');
  els.lessonBody.classList.add('hidden');
  els.lessonQaSection.classList.add('hidden');
  els.lessonError.classList.add('hidden');

  try {
    const updated = await api.generateLesson(lessonId, {
      teaching_style: style,
      force_regenerate: forceRegenerate,
    });
    state.activeLesson = updated;
    // Sync flat list & syllabus status
    const flatItem = state.lessonsFlat.find((l) => l.id === updated.id);
    if (flatItem) {
      flatItem.status = updated.status;
      flatItem.teaching_style = updated.teaching_style;
    }
    renderSyllabusTree();
    renderLessonMeta(updated);
    renderLessonBody(updated);
    renderLessonQA(updated.qa_messages);
  } catch (err) {
    els.lessonError.textContent = err.message;
    els.lessonError.classList.remove('hidden');
  } finally {
    els.lessonLoading.classList.add('hidden');
  }
}

function renderLessonMeta(lesson) {
  els.lessonModuleBadge.textContent = `Chương ${lesson.module_index}: ${lesson.module_title}`;
  els.lessonStatusBadge.textContent = lesson.is_completed
    ? 'Đã hoàn thành'
    : lesson.status === 'ready'
      ? 'Đã biên soạn'
      : 'Chưa tạo';
  els.lessonStatusBadge.className = `badge ${lesson.is_completed ? 'badge-success' : 'badge-neutral'}`;
  els.selectTeachingStyle.value = lesson.teaching_style || 'academic';
  els.btnToggleComplete.textContent = lesson.is_completed
    ? '✓ Đã hoàn thành'
    : '✓ Đánh dấu hoàn thành';

  els.lessonTitle.textContent = `${lesson.module_index}.${lesson.lesson_index} ${lesson.title}`;
  els.lessonGoal.textContent = lesson.brief_goal;

  els.lessonAssignedSources.innerHTML = '<span class="small muted">Nguồn bài học:</span>';
  for (const code of lesson.segment_codes || []) {
    const seg = state.segmentMap[code];
    if (!seg) continue;
    els.lessonAssignedSources.appendChild(
      createCitationPill({
        segment_code: code,
        location_label: seg.location_label,
        heading: seg.heading,
      })
    );
  }

  const idx = state.lessonsFlat.findIndex((l) => l.id === lesson.id);
  els.btnPrevLesson.disabled = idx <= 0;
  els.btnNextLesson.disabled = idx < 0 || idx >= state.lessonsFlat.length - 1;
}

function renderLessonBody(lesson) {
  const c = lesson.content;
  if (!c) return;
  els.lessonBody.innerHTML = '';
  els.lessonBody.classList.remove('hidden');
  els.lessonQaSection.classList.remove('hidden');

  if (c.accuracy_notes) {
    const note = document.createElement('div');
    note.className = 'alert alert-warn';
    note.textContent = `Lưu ý độ chính xác từ tài liệu gốc: ${c.accuracy_notes}`;
    els.lessonBody.appendChild(note);
  }

  // Objectives + Core Summary
  const introCard = document.createElement('section');
  introCard.className = 'lesson-card';
  introCard.innerHTML = '<h3>🎯 Mục tiêu &amp; Tóm tắt cốt lõi</h3>';
  if (Array.isArray(c.learning_objectives) && c.learning_objectives.length) {
    const ul = document.createElement('ul');
    ul.className = 'objectives-list';
    for (const obj of c.learning_objectives) {
      const li = document.createElement('li');
      li.textContent = obj;
      ul.appendChild(li);
    }
    introCard.appendChild(ul);
  }
  const summaryDiv = document.createElement('div');
  summaryDiv.className = 'markdown-content';
  summaryDiv.style.marginTop = '12px';
  renderRichText(summaryDiv, c.core_summary || '', state.segmentMap);
  introCard.appendChild(summaryDiv);
  els.lessonBody.appendChild(introCard);

  // Teaching sections
  for (const sec of c.teaching_sections || []) {
    const card = document.createElement('section');
    card.className = 'lesson-card';

    const h2 = document.createElement('h2');
    h2.textContent = sec.heading;
    card.appendChild(h2);

    const bodyDiv = document.createElement('div');
    bodyDiv.className = 'markdown-content';
    renderRichText(bodyDiv, sec.explanation_markdown || '', state.segmentMap);
    card.appendChild(bodyDiv);

    if (sec.illustrative_example) {
      const ex = sec.illustrative_example;
      const box = document.createElement('div');
      box.className = `example-box ${ex.is_from_document ? '' : 'example-extra'}`;

      const head = document.createElement('div');
      head.className = 'example-box-header';
      const titleSpan = document.createElement('span');
      titleSpan.textContent = ex.title || 'Ví dụ minh họa';
      const tag = document.createElement('span');
      tag.className = `badge ${ex.is_from_document ? 'badge-success' : 'badge-warn'}`;
      tag.textContent = ex.is_from_document ? 'Ví dụ từ tài liệu' : 'Ví dụ minh họa thêm';
      head.append(titleSpan, tag);

      const exBody = document.createElement('div');
      exBody.className = 'markdown-content';
      renderRichText(exBody, ex.content_markdown || '', state.segmentMap);

      box.append(head, exBody);
      card.appendChild(box);
    }

    if (Array.isArray(sec.citations) && sec.citations.length) {
      const row = document.createElement('div');
      row.className = 'citations-row';
      const label = document.createElement('span');
      label.className = 'small muted';
      label.textContent = 'Đối chiếu nguồn:';
      row.appendChild(label);
      for (const cite of sec.citations) {
        row.appendChild(createCitationPill(cite));
      }
      card.appendChild(row);
    }

    els.lessonBody.appendChild(card);
  }

  // Key terms & formulas
  if (Array.isArray(c.key_terms_and_formulas) && c.key_terms_and_formulas.length) {
    const termsCard = document.createElement('section');
    termsCard.className = 'lesson-card';
    termsCard.innerHTML = '<h3>🔑 Thuật ngữ &amp; Công thức trọng tâm</h3>';
    for (const item of c.key_terms_and_formulas) {
      const row = document.createElement('div');
      row.className = 'term-item';
      const name = document.createElement('div');
      name.className = 'term-name';
      name.textContent = item.term;
      const def = document.createElement('div');
      def.className = 'markdown-content';
      renderRichText(def, item.definition || '', state.segmentMap);
      row.append(name, def);
      termsCard.appendChild(row);
    }
    els.lessonBody.appendChild(termsCard);
  }

  // Quick checks
  if (Array.isArray(c.quick_checks) && c.quick_checks.length) {
    const qcCard = document.createElement('section');
    qcCard.className = 'lesson-card';
    qcCard.innerHTML = '<h3>✅ Kiểm tra hiểu bài nhanh</h3>';

    c.quick_checks.forEach((chk, idx) => {
      const item = document.createElement('div');
      item.className = 'quick-check-card';

      const q = document.createElement('div');
      q.className = 'markdown-content';
      renderRichText(q, `**Câu ${idx + 1}:** ${chk.question}`, state.segmentMap);
      item.appendChild(q);

      if (Array.isArray(chk.options) && chk.options.length) {
        const ol = document.createElement('ol');
        ol.className = 'quick-check-options';
        for (const opt of chk.options) {
          const li = document.createElement('li');
          li.textContent = opt;
          ol.appendChild(li);
        }
        item.appendChild(ol);
      }

      const toggleBtn = document.createElement('button');
      toggleBtn.type = 'button';
      toggleBtn.className = 'btn btn-secondary btn-sm';
      toggleBtn.textContent = 'Xem đáp án & dẫn chứng';

      const ansBox = document.createElement('div');
      ansBox.className = 'quick-check-answer hidden';
      const ansText = document.createElement('div');
      ansText.className = 'markdown-content';
      renderRichText(
        ansText,
        `**Đáp án:** ${chk.correct_answer}\n\n${chk.explanation || ''}`,
        state.segmentMap
      );
      ansBox.appendChild(ansText);

      if (Array.isArray(chk.citations) && chk.citations.length) {
        const citeRow = document.createElement('div');
        citeRow.className = 'citations-row';
        for (const cite of chk.citations) {
          citeRow.appendChild(createCitationPill(cite));
        }
        ansBox.appendChild(citeRow);
      }

      toggleBtn.addEventListener('click', () => {
        const willShow = ansBox.classList.contains('hidden');
        ansBox.classList.toggle('hidden');
        toggleBtn.textContent = willShow ? 'Ẩn đáp án' : 'Xem đáp án & dẫn chứng';
      });

      item.append(toggleBtn, ansBox);
      qcCard.appendChild(item);
    });

    els.lessonBody.appendChild(qcCard);
  }
}

function renderLessonQA(messages = []) {
  els.qaMessages.innerHTML = '';
  if (!messages.length) {
    els.qaMessages.innerHTML =
      '<div class="small muted">Chưa có câu hỏi nào. Bạn có thể hỏi bất kỳ chi tiết nào liên quan đến bài học này.</div>';
    return;
  }

  for (const msg of messages) {
    const bubble = document.createElement('div');
    bubble.className = `qa-msg ${msg.role === 'user' ? 'qa-msg-user' : 'qa-msg-assistant'}`;
    if (msg.is_out_of_scope) {
      bubble.classList.add('qa-msg-out-of-scope');
    }

    if (msg.role === 'user') {
      bubble.textContent = msg.message;
    } else {
      const content = document.createElement('div');
      content.className = 'markdown-content';
      renderRichText(content, msg.message, state.segmentMap);
      bubble.appendChild(content);

      if (Array.isArray(msg.citations) && msg.citations.length) {
        const row = document.createElement('div');
        row.className = 'citations-row';
        for (const cite of msg.citations) {
          row.appendChild(createCitationPill(cite));
        }
        bubble.appendChild(row);
      }
    }
    els.qaMessages.appendChild(bubble);
  }
  els.qaMessages.scrollTop = els.qaMessages.scrollHeight;
}

// ============================================================
// Source Inspector & 1-Click Citation Jump
// ============================================================

function renderSourceSegments(highlightCode = null) {
  els.sourceSegmentsList.innerHTML = '';
  const query = state.sourceQuery.trim().toLowerCase();
  const lessonCodes = new Set(state.activeLesson?.segment_codes || []);

  let filtered = state.segments;
  if (state.sourceFilter === 'lesson' && lessonCodes.size > 0 && !query) {
    filtered = filtered.filter((s) => lessonCodes.has(s.segment_code));
  }
  if (query) {
    filtered = filtered.filter(
      (s) =>
        s.segment_code.toLowerCase().includes(query) ||
        s.location_label.toLowerCase().includes(query) ||
        s.heading.toLowerCase().includes(query) ||
        s.content.toLowerCase().includes(query)
    );
  }

  els.sourceCountLabel.textContent = `${filtered.length} / ${state.segments.length} đoạn`;

  for (const seg of filtered) {
    const card = document.createElement('div');
    card.className = 'segment-card';
    card.id = `source-seg-${seg.segment_code}`;
    if (highlightCode && seg.segment_code === highlightCode) {
      card.classList.add('is-highlighted');
    }

    const meta = document.createElement('div');
    meta.className = 'segment-meta';
    const codeSpan = document.createElement('span');
    codeSpan.className = 'segment-code';
    codeSpan.textContent = `[${seg.segment_code}]`;

    const locSpan = document.createElement('span');
    locSpan.className = 'badge badge-neutral';
    locSpan.textContent = seg.location_label;

    meta.append(codeSpan, locSpan);
    if (seg.heading) {
      const headSpan = document.createElement('span');
      headSpan.className = 'muted';
      headSpan.textContent = seg.heading;
      meta.appendChild(headSpan);
    }
    if (seg.is_ocr) {
      const ocrSpan = document.createElement('span');
      ocrSpan.className = 'badge badge-warn';
      ocrSpan.textContent = 'OCR';
      meta.appendChild(ocrSpan);
    }

    const body = document.createElement('div');
    body.className = 'segment-content';
    body.textContent = seg.content;

    card.append(meta, body);
    els.sourceSegmentsList.appendChild(card);
  }
}

function jumpToSourceSegment(segmentCode) {
  const code = segmentCode.toUpperCase();
  // Ensure source pane is visible
  els.viewWorkspace.classList.remove('source-collapsed');

  const lessonCodes = new Set(state.activeLesson?.segment_codes || []);
  if (state.sourceFilter === 'lesson' && !lessonCodes.has(code)) {
    state.sourceFilter = 'all';
    els.filterLessonSegments.classList.remove('active');
    els.filterAllSegments.classList.add('active');
  }
  if (state.sourceQuery) {
    state.sourceQuery = '';
    els.sourceSearchInput.value = '';
  }

  renderSourceSegments(code);
  const target = document.getElementById(`source-seg-${code}`);
  if (target) {
    target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    setTimeout(() => target.classList.remove('is-highlighted'), 3500);
  }
}

// ============================================================
// Settings Modal
// ============================================================

async function openSettingsModal() {
  els.settingsTestResult.classList.add('hidden');
  els.inputApiKey.value = '';
  const s = await refreshSettingsBadge();
  if (s) {
    els.currentKeyHint.textContent = s.has_api_key
      ? `API Key hiện tại: ${s.api_key_masked}`
      : 'Chưa cấu hình API Key. Bạn có thể lấy miễn phí tại Google AI Studio.';
    els.selectModel.value = s.gemini_model;
    els.selectDefaultStyle.value = s.default_teaching_style;
    els.selectDefaultLang.value = s.default_language;
  }
  els.settingsModal.classList.remove('hidden');
}

function closeSettingsModal() {
  els.settingsModal.classList.add('hidden');
}

// ============================================================
// Event Wiring
// ============================================================

function initEvents() {
  els.btnTheme.addEventListener('click', () => {
    applyTheme(state.theme === 'dark' ? 'light' : 'dark');
  });

  const goHome = async () => {
    switchView('library');
    await loadDocuments();
  };
  els.btnHome.addEventListener('click', goHome);
  els.btnBackLibrary.addEventListener('click', goHome);

  els.btnToggleSource.addEventListener('click', () => {
    els.viewWorkspace.classList.toggle('source-collapsed');
  });

  els.btnRefreshDocs.addEventListener('click', loadDocuments);

  els.btnChooseFile.addEventListener('click', (e) => {
    e.stopPropagation();
    els.fileInput.click();
  });
  els.dropzone.addEventListener('click', () => els.fileInput.click());
  els.dropzone.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      els.fileInput.click();
    }
  });
  els.fileInput.addEventListener('change', (e) => {
    const file = e.target.files?.[0];
    if (file) handleFileUpload(file);
  });

  els.dropzone.addEventListener('dragover', (e) => {
    e.preventDefault();
    els.dropzone.classList.add('drag-over');
  });
  els.dropzone.addEventListener('dragleave', () => {
    els.dropzone.classList.remove('drag-over');
  });
  els.dropzone.addEventListener('drop', (e) => {
    e.preventDefault();
    els.dropzone.classList.remove('drag-over');
    const file = e.dataTransfer?.files?.[0];
    if (file) handleFileUpload(file);
  });

  // Global citation pill click delegation
  document.addEventListener('click', (e) => {
    const pill = e.target.closest('.citation-pill');
    if (pill && pill.dataset.segment) {
      jumpToSourceSegment(pill.dataset.segment);
    }
  });

  els.btnRegenerateLesson.addEventListener('click', () => {
    if (!state.activeLesson) return;
    runLessonGeneration(state.activeLesson.id, els.selectTeachingStyle.value, true);
  });

  els.selectTeachingStyle.addEventListener('change', () => {
    if (!state.activeLesson) return;
    runLessonGeneration(state.activeLesson.id, els.selectTeachingStyle.value, false);
  });

  els.btnToggleComplete.addEventListener('click', async () => {
    if (!state.activeLesson) return;
    try {
      const updated = await api.updateLessonProgress(
        state.activeLesson.id,
        !state.activeLesson.is_completed
      );
      state.activeLesson = updated;
      state.course = await api.getCourse(state.activeDocId);
      state.lessonsFlat = state.course.modules.flatMap((m) => m.lessons);
      renderCourseHeader();
      renderSyllabusTree();
      renderLessonMeta(updated);
      showToast(
        updated.is_completed ? 'Đã đánh dấu hoàn thành bài học!' : 'Đã bỏ đánh dấu hoàn thành.',
        'success'
      );
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  els.btnPrevLesson.addEventListener('click', () => {
    if (!state.activeLesson) return;
    const idx = state.lessonsFlat.findIndex((l) => l.id === state.activeLesson.id);
    if (idx > 0) selectLesson(state.lessonsFlat[idx - 1].id);
  });

  els.btnNextLesson.addEventListener('click', () => {
    if (!state.activeLesson) return;
    const idx = state.lessonsFlat.findIndex((l) => l.id === state.activeLesson.id);
    if (idx >= 0 && idx < state.lessonsFlat.length - 1) {
      selectLesson(state.lessonsFlat[idx + 1].id);
    }
  });

  els.qaForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!state.activeLesson) return;
    const q = els.qaInput.value.trim();
    if (!q) return;

    els.btnQaSend.disabled = true;
    els.qaInput.disabled = true;
    try {
      const added = await api.askLessonQuestion(state.activeLesson.id, q);
      state.activeLesson.qa_messages = [...(state.activeLesson.qa_messages || []), ...added];
      renderLessonQA(state.activeLesson.qa_messages);
      els.qaInput.value = '';
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      els.btnQaSend.disabled = false;
      els.qaInput.disabled = false;
      els.qaInput.focus();
    }
  });

  els.filterLessonSegments.addEventListener('click', () => {
    state.sourceFilter = 'lesson';
    els.filterLessonSegments.classList.add('active');
    els.filterAllSegments.classList.remove('active');
    renderSourceSegments();
  });

  els.filterAllSegments.addEventListener('click', () => {
    state.sourceFilter = 'all';
    els.filterAllSegments.classList.add('active');
    els.filterLessonSegments.classList.remove('active');
    renderSourceSegments();
  });

  els.sourceSearchInput.addEventListener('input', (e) => {
    state.sourceQuery = e.target.value;
    renderSourceSegments();
  });

  // Settings Modal
  els.btnOpenSettings.addEventListener('click', openSettingsModal);
  els.btnCloseSettings.addEventListener('click', closeSettingsModal);
  els.settingsModal.addEventListener('click', (e) => {
    if (e.target === els.settingsModal) closeSettingsModal();
  });

  els.btnTestGemini.addEventListener('click', async () => {
    els.btnTestGemini.disabled = true;
    els.settingsTestResult.classList.add('hidden');
    try {
      const payload = {
        gemini_model: els.selectModel.value,
      };
      if (els.inputApiKey.value.trim()) {
        payload.gemini_api_key = els.inputApiKey.value.trim();
      }
      const res = await api.testGemini(payload);
      els.settingsTestResult.className = `alert ${res.ok ? 'alert-success' : 'alert-error'}`;
      els.settingsTestResult.textContent = res.message;
      els.settingsTestResult.classList.remove('hidden');
    } catch (err) {
      els.settingsTestResult.className = 'alert alert-error';
      els.settingsTestResult.textContent = err.message;
      els.settingsTestResult.classList.remove('hidden');
    } finally {
      els.btnTestGemini.disabled = false;
    }
  });

  els.settingsForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const payload = {
      gemini_model: els.selectModel.value,
      default_teaching_style: els.selectDefaultStyle.value,
      default_language: els.selectDefaultLang.value,
    };
    if (els.inputApiKey.value.trim()) {
      payload.gemini_api_key = els.inputApiKey.value.trim();
    }
    try {
      await api.updateSettings(payload);
      await refreshSettingsBadge();
      showToast('Đã lưu cài đặt.', 'success');
      closeSettingsModal();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });
}

async function bootstrap() {
  applyTheme(state.theme);
  initEvents();
  await refreshSettingsBadge();
  await loadDocuments();
}

bootstrap();
