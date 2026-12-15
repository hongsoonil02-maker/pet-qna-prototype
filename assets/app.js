/* ===== 닥터펫 Q&A prototype — app.js ===== */
(function () {
  'use strict';

  const LIKES_KEY = 'dpet_likes_v1';
  const QUESTIONS_KEY = 'dpet_questions_v1';

  const catById = Object.fromEntries(CATEGORIES.map(c => [c.id, c]));
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  /* ---------- storage (실패해도 앱이 죽지 않게) ---------- */
  function readLS(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      if (!raw) return fallback;
      const parsed = JSON.parse(raw);
      return parsed == null ? fallback : parsed;
    } catch (err) {
      return fallback;
    }
  }
  function writeLS(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch (err) {
      /* 저장 실패는 화면 동작에 영향을 주지 않는다 */
    }
  }

  const savedLikes = readLS(LIKES_KEY, {});
  const liked = new Set(Array.isArray(savedLikes) ? savedLikes : Object.keys(savedLikes || {}));
  const userQuestions = readLS(QUESTIONS_KEY, []);
  const archive = QA_ITEMS.slice();

  let state = { cat: 'all', query: '', items: [] };

  function allItems() {
    return userQuestions.concat(archive);
  }

  /* ---------- helpers ---------- */
  function toCount(v) {
    const n = Number(v);
    return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
  }

  function formatDate(iso) {
    if (!iso) return '';
    const parts = String(iso).split('-');
    if (parts.length !== 3) return iso;
    return `${Number(parts[0])}.${Number(parts[1])}.${Number(parts[2])}`;
  }

  function normalize(text) {
    return String(text == null ? '' : text).toLowerCase().replace(/\s+/g, ' ').trim();
  }

  function searchText(item) {
    const parts = [item.title, item.q, item.species, item.meta, item.petName, catById[item.cat] ? catById[item.cat].label : ''];
    (item.answer || []).forEach(function (b) {
      if (b.h) parts.push(b.h);
      if (b.p) parts.push(b.p);
      if (b.list) parts.push(b.list.join(' '));
    });
    if (item.care) parts.push(item.care);
    (item.tags || []).forEach(t => parts.push(t));
    return normalize(parts.join(' '));
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function clearNode(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function queryMatches(item) {
    if (state.cat !== 'all' && item.cat !== state.cat) return false;
    const q = normalize(state.query);
    if (!q) return true;
    const hay = searchText(item);
    return q.split(' ').every(token => hay.indexOf(token) !== -1);
  }

  /* ---------- category chips ---------- */
  function renderChips() {
    const wrap = $('#categoryChips');
    clearNode(wrap);
    const items = allItems();
    CATEGORIES.forEach(function (cat) {
      const count = cat.id === 'all' ? items.length : items.filter(i => i.cat === cat.id).length;
      const btn = el('button', 'chip-btn');
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(state.cat === cat.id));
      btn.dataset.cat = cat.id;
      btn.appendChild(el('span', null, cat.label));
      btn.appendChild(el('span', 'n', String(count)));
      btn.addEventListener('click', function () {
        state.cat = cat.id;
        renderChips();
        renderGrid();
      });
      wrap.appendChild(btn);
    });
  }

  /* ---------- cards ---------- */
  function cardHash(id) {
    return '#c-' + id;
  }

  function buildCard(item) {
    const cat = catById[item.cat] || catById.all;
    const card = el('article', 'qa-card');
    card.dataset.id = item.id;

    const top = el('div', 'qa-card__top');
    top.appendChild(el('span', 'qa-card__cat ' + (cat.cls || ''), cat.label));
    top.appendChild(el('span', 'qa-card__species', item.species));
    if (item.pending) top.appendChild(el('span', 'qa-card__new', '검토 중'));
    card.appendChild(top);

    // 제목은 실제 링크(#c-id)로 두어 크롤러·새 탭·키보드에서도 열린다.
    const title = el('h3', 'qa-card__title');
    const link = el('a', 'qa-card__link', item.title);
    link.href = cardHash(item.id);
    title.appendChild(link);
    card.appendChild(title);
    card.appendChild(el('p', 'qa-card__excerpt', item.pending
      ? '질문이 접수되었습니다. 원장님 검토 후 답변이 이 목록에 표시됩니다.'
      : (item.answer && item.answer[0] && item.answer[0].p ? item.answer[0].p : '')));

    const meta = el('div', 'qa-card__meta');
    const who = el('span', 'who');
    who.appendChild(el('span', 'mini', '김'));
    who.appendChild(el('span', null, '김동준 원장'));
    meta.appendChild(who);

    const help = el('span', 'help' + (liked.has(item.id) ? ' on' : ''), '· 도움돼요 ' + (toCount(item.helps) + (liked.has(item.id) ? 1 : 0)));
    meta.appendChild(help);
    meta.appendChild(el('span', 'sp', formatDate(item.date)));
    card.appendChild(meta);

    return card;
  }

  function renderGrid() {
    const grid = $('#qaGrid');
    const items = allItems().filter(queryMatches);
    state.items = items;
    clearNode(grid);

    items.forEach(function (item) {
      grid.appendChild(buildCard(item));
    });

    const hasItems = items.length > 0;
    $('#emptyState').hidden = hasItems;
    grid.hidden = !hasItems;

    const summary = $('#resultSummary');
    const total = allItems().length;
    if (state.query.trim() || state.cat !== 'all') {
      summary.textContent = '검색 결과 ' + items.length + '건 / 전체 ' + total + '건';
    } else {
      summary.textContent = '전체 ' + total + '건';
    }

    const chip = $('#archiveCountChip');
    if (chip) chip.textContent = '누적 상담 예시 ' + total + '건';
  }

  /* ---------- search ---------- */
  const searchInput = $('#searchInput');
  const searchClear = $('#searchClear');
  let searchTimer = null;

  searchInput.addEventListener('input', function () {
    searchClear.hidden = !searchInput.value;
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(function () {
      state.query = searchInput.value;
      renderGrid();
    }, 120);
  });
  searchClear.addEventListener('click', function () {
    searchInput.value = '';
    searchClear.hidden = true;
    state.query = '';
    renderGrid();
    searchInput.focus();
  });

  /* ---------- modal plumbing ---------- */
  let lastFocused = null;
  let openModalEl = null;

  function openModal(modal) {
    lastFocused = document.activeElement;
    modal.hidden = false;
    openModalEl = modal;
    document.body.style.overflow = 'hidden';
    const focusTarget = modal.querySelector('[data-autofocus]') || modal.querySelector('.icon-btn') || modal;
    window.setTimeout(function () { try { focusTarget.focus(); } catch (e) {} }, 30);
  }

  function closeModal(modal) {
    modal.hidden = true;
    if (modal.id === 'detailModal') clearDetailHash();
    if (openModalEl === modal) openModalEl = null;
    document.body.style.overflow = '';
    if (lastFocused && typeof lastFocused.focus === 'function') {
      try { lastFocused.focus(); } catch (e) {}
    }
    lastFocused = null;
  }

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && openModalEl) {
      closeModal(openModalEl);
    }
    if (e.key === 'Tab' && openModalEl) {
      const focusables = $$('a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])', openModalEl)
        .filter(n => n.offsetParent !== null || n === document.activeElement);
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    }
  });

  /* ---------- detail modal ---------- */
  const detailModal = $('#detailModal');
  let currentDetailId = null;
  const baseTitle = document.title;

  /* 사례별 고유 주소(#c-q01) — 공유·검색·AI 인용이 카드 단위로 가능하도록 */
  function detailIdFromHash(hash) {
    const h = String(hash || '');
    return h.indexOf('#c-') === 0 ? decodeURIComponent(h.slice(3)) : null;
  }

  function writeDetailHash(id) {
    try {
      history.replaceState(null, '', location.pathname + location.search + cardHash(id));
    } catch (e) { /* 파일 직접 열기 등에서는 해시를 못 쓸 수 있다 */ }
  }

  function clearDetailHash() {
    if (!detailIdFromHash(location.hash)) return;
    try {
      history.replaceState(null, '', location.pathname + location.search);
    } catch (e) {}
    document.title = baseTitle;
  }

  window.addEventListener('hashchange', function () {
    const id = detailIdFromHash(location.hash);
    if (id && id !== currentDetailId) openDetail(id);
  });

  function helpLabel(item) {
    return liked.has(item.id) ? '도움됐어요' : '도움돼요';
  }

  function openDetail(id) {
    const item = allItems().filter(i => i.id === id)[0];
    if (!item) return;
    currentDetailId = id;
    const cat = catById[item.cat] || catById.all;

    const chips = $('#detailChips');
    clearNode(chips);
    chips.appendChild(el('span', 'qa-card__cat ' + (cat.cls || ''), cat.label));
    chips.appendChild(el('span', 'qa-card__species', item.species));
    if (item.meta) chips.appendChild(el('span', 'chip chip--outline', item.meta));
    if (item.pending) chips.appendChild(el('span', 'qa-card__new', '검토 중'));

    $('#detailTitle').textContent = item.title;

    const metaLine = $('#detailMeta');
    metaLine.textContent = '';
    const who = (item.pending ? '질문 접수' : (item.petName ? item.petName + ' 보호자' : '보호자'))
      + ' · ' + formatDate(item.date)
      + (item.pending ? '' : ' · 조회 ' + toCount(item.views).toLocaleString('ko-KR'));
    metaLine.appendChild(document.createTextNode(who));

    const body = $('#detailBody');
    clearNode(body);

    // 질문 원문
    const qBox = el('section', 'dq');
    qBox.appendChild(el('span', 'dq__label', '보호자 질문'));
    qBox.appendChild(el('p', 'dq__text', item.q));
    const info = el('div', 'dq__info');
    [item.species, item.meta, item.petName ? '이름 ' + item.petName : null].filter(Boolean).forEach(function (t) {
      info.appendChild(el('span', null, t));
    });
    qBox.appendChild(info);
    body.appendChild(qBox);

    if (item.pending) {
      const wait = el('section', 'answer__care');
      wait.appendChild(el('h4', null, '답변 준비 중입니다'));
      wait.appendChild(el('p', null, '질문이 접수되었습니다. 김동준 원장이 확인한 뒤 답변이 게시되며, 게시되면 상담 사례 목록 맨 위에 표시됩니다. 응급 증상이 있다면 답변을 기다리지 말고 동물병원에 내원해 주세요.'));
      body.appendChild(wait);
    } else {
      const whoBlock = el('div', 'answer__who');
      const av = el('div', 'avatar', '김');
      whoBlock.appendChild(av);
      const whoText = el('div');
      whoText.appendChild(el('strong', null, '김동준 원장'));
      whoText.appendChild(el('span', null, '하남사랑동물병원 · 수의사 · 답변 ' + formatDate(item.date)));
      whoBlock.appendChild(whoText);
      body.appendChild(whoBlock);

      (item.answer || []).forEach(function (block) {
        if (block.type === 'vet') {
          const vet = el('section', 'answer__vet');
          vet.appendChild(el('span', 'answer__vet-label', block.h || '진료실 메모 · 김동준 원장'));
          vet.appendChild(el('p', null, block.p));
          body.appendChild(vet);
          return;
        }
        const sec = el('section', 'answer__block' + (block.type === 'emergency' ? ' answer__emergency' : ''));
        if (block.h) sec.appendChild(el('h4', null, block.h));
        if (block.p) sec.appendChild(el('p', null, block.p));
        if (block.list) {
          const ul = el('ul');
          block.list.forEach(t => ul.appendChild(el('li', null, t)));
          sec.appendChild(ul);
        }
        body.appendChild(sec);
      });

      if (item.care) {
        const care = el('section', 'answer__care');
        care.appendChild(el('h4', null, '한 가지만 더'));
        care.appendChild(el('p', null, item.care));
        body.appendChild(care);
      }
    }

    if (item.tags && item.tags.length) {
      const tags = el('div', 'detail__tags');
      item.tags.forEach(t => tags.appendChild(el('span', 'chip chip--outline', '#' + t)));
      body.appendChild(tags);
    }

    const disc = el('p', 'detail__disc');
    disc.innerHTML = '<b>안내</b> · 이 답변은 수의사법상 진단·처방이 아닌 참고용 건강 정보입니다. 같은 증상도 검사 결과에 따라 원인이 달라질 수 있으니, 정확한 진단은 내원해 주세요.';
    body.appendChild(disc);

    $('#detailHelpCount').textContent = String(toCount(item.helps) + (liked.has(item.id) ? 1 : 0));
    const helpBtn = $('#detailHelp');
    helpBtn.setAttribute('aria-pressed', String(liked.has(item.id)));
    helpBtn.querySelector('span').textContent = helpLabel(item);
    helpBtn.disabled = !!item.pending;

    body.scrollTop = 0;
    openModal(detailModal);
    $('#detailTitle').setAttribute('tabindex', '-1');
    writeDetailHash(item.id);
    document.title = item.title + ' · 닥터펫 Q&A';
  }

  $('#detailHelp').addEventListener('click', function () {
    if (!currentDetailId) return;
    const item = allItems().filter(i => i.id === currentDetailId)[0];
    if (!item) return;
    const base = toCount(item.helps);
    item.helps = base;
    if (liked.has(item.id)) liked.delete(item.id);
    else liked.add(item.id);
    item.helps = base; // 저장값은 원본 유지, 화면 표시는 +1
    writeLS(LIKES_KEY, Array.from(liked));

    const btn = $('#detailHelp');
    btn.setAttribute('aria-pressed', String(liked.has(item.id)));
    btn.querySelector('span').textContent = helpLabel(item);
    $('#detailHelpCount').textContent = String(base + (liked.has(item.id) ? 1 : 0));
    renderGrid();
    if (liked.has(item.id)) showToast('도움됐어요로 표시했습니다.');
  });

  $$('[data-close-detail]').forEach(n => n.addEventListener('click', () => closeModal(detailModal)));

  /* ---------- question form ---------- */
  const formModal = $('#formModal');
  const form = $('#questionForm');
  const questionText = $('#questionText');
  const questionCount = $('#questionCount');

  questionText.addEventListener('input', function () {
    questionCount.textContent = String(questionText.value.length);
  });

  function clearErrors() {
    $$('.field.has-error, .agree.has-error', form).forEach(function (n) {
      n.classList.remove('has-error');
    });
    $$('.err', form).forEach(n => n.remove());
    $('#formError').hidden = true;
    $('#formError').textContent = '';
  }

  function fieldError(input, message) {
    const field = input.closest('.field') || input.closest('.agree') || input.parentElement;
    field.classList.add('has-error');
    const p = el('span', 'err', message);
    if (input.closest('.agree')) field.appendChild(p);
    else field.appendChild(p);
  }

  function validate() {
    clearErrors();
    const errors = [];
    const age = $('#petAge');
    const weight = $('#petWeight');
    const cat = $('#symptomCat');
    const agree = $('#agreeCheck');

    if (!age.value.trim()) { fieldError(age, '나이를 적어 주세요. (예: 14살)'); errors.push('나이'); }
    if (!weight.value.trim()) { fieldError(weight, '체중을 적어 주세요. (예: 3.6kg)'); errors.push('체중'); }
    if (!cat.value) { fieldError(cat, '증상 분야를 선택해 주세요.'); errors.push('증상 분야'); }
    if (questionText.value.trim().length < 10) { fieldError(questionText, '증상을 10자 이상 적어 주세요.'); errors.push('질문 내용'); }
    if (!agree.checked) {
      agree.closest('.agree').classList.add('has-error');
      fieldError(agree, '필수 확인 항목에 동의해 주세요.');
      errors.push('필수 확인');
    }

    if (errors.length) {
      const box = $('#formError');
      box.textContent = errors.join(', ') + ' 항목을 확인해 주세요.';
      box.hidden = false;
      const firstBad = form.querySelector('.has-error');
      if (firstBad) {
        const focusable = firstBad.querySelector('input, select, textarea') || firstBad;
        try { focusable.focus({ preventScroll: false }); } catch (e) {}
        firstBad.scrollIntoView({ block: 'center', behavior: 'smooth' });
      }
      return false;
    }
    return true;
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    if (!validate()) return;

    const species = (form.querySelector('input[name="species"]:checked') || {}).value || '강아지';
    const ageRaw = $('#petAge').value.trim();
    const weightRaw = $('#petWeight').value.trim();
    const catValue = $('#symptomCat').value;
    const qText = questionText.value.trim();
    const petName = $('#petName').value.trim();
    const today = new Date();
    const iso = today.getFullYear() + '-' + String(today.getMonth() + 1).padStart(2, '0') + '-' + String(today.getDate()).padStart(2, '0');

    const shortTitle = qText.replace(/\s+/g, ' ').slice(0, 44) + (qText.length > 44 ? '…' : '');

    const item = {
      id: 'u' + Date.now(),
      cat: catValue,
      species: species,
      meta: species + ' · ' + ageRaw + ' · ' + weightRaw,
      title: shortTitle,
      q: qText,
      petName: petName || '',
      answer: [],
      pending: true,
      date: iso,
      helps: 0,
      views: 0,
      tags: []
    };

    userQuestions.unshift(item);
    writeLS(QUESTIONS_KEY, userQuestions);

    form.reset();
    questionCount.textContent = '0';
    clearErrors();
    closeModal(formModal);

    state.cat = 'all';
    state.query = '';
    searchInput.value = '';
    searchClear.hidden = true;
    renderChips();
    renderGrid();

    window.setTimeout(function () {
      const card = document.querySelector('.qa-card[data-id="' + item.id + '"]');
      if (card) {
        card.scrollIntoView({ block: 'center', behavior: 'smooth' });
        card.style.transition = 'box-shadow .3s, border-color .3s';
        card.style.borderColor = '#7CC3A3';
        card.style.boxShadow = '0 0 0 4px rgba(23,120,95,.15), 0 12px 30px rgba(14,92,74,.18)';
        window.setTimeout(function () {
          card.style.borderColor = '';
          card.style.boxShadow = '';
        }, 2600);
      }
    }, 120);

    showToast('질문이 접수되었습니다. 검토 후 답변드릴게요.');
  });

  $$('[data-close-form]').forEach(n => n.addEventListener('click', () => closeModal(formModal)));
  $$('[data-open-form]').forEach(function (btn) {
    btn.addEventListener('click', function (e) {
      e.preventDefault();
      if (openModalEl && openModalEl !== formModal) closeModal(openModalEl);
      openModal(formModal);
      window.setTimeout(function () {
        const first = $('#petAge');
        if (first) first.focus();
      }, 60);
    });
  });

  /* ---------- toast ---------- */
  let toastTimer = null;
  function showToast(message) {
    const toast = $('#toast');
    clearNode(toast);
    const check = el('span', 'toast__check', '✓');
    toast.appendChild(check);
    toast.appendChild(el('span', null, message));
    toast.hidden = false;
    window.requestAnimationFrame(function () { toast.classList.add('is-visible'); });
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () {
      toast.classList.remove('is-visible');
      window.setTimeout(function () { toast.hidden = true; }, 250);
    }, 3200);
  }

  /* ---------- header on scroll ---------- */
  const header = $('#siteHeader');
  let ticking = false;
  window.addEventListener('scroll', function () {
    if (ticking) return;
    ticking = true;
    window.requestAnimationFrame(function () {
      header.classList.toggle('site-header--compact', window.scrollY > 30);
      ticking = false;
    });
  }, { passive: true });

  /* ---------- boot ---------- */
  renderChips();
  renderGrid();

  const bootDetailId = detailIdFromHash(location.hash);
  if (bootDetailId) {
    const bootItem = allItems().filter(i => i.id === bootDetailId)[0];
    if (bootItem) {
      window.setTimeout(function () { openDetail(bootItem.id); }, 0);
    } else {
      clearDetailHash();
    }
  }
})();
