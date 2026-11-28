const state = { session: null, page: 'chat', control: null, activeSessionId: null };
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const esc = (value = '') => String(value).replace(/[&<>'"]/g, (c) => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', "'":'&#039;', '"':'&quot;' })[c]);
const initials = (value = '') => value.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join('').toUpperCase();
const welcomeText = (persona) => `Hey ${persona.name} — thank you for making the time to speak with us. Your experience is very valuable, and we want to preserve the practical knowledge that future colleagues will need. Let me know when you are ready to start!`;
function resetSessionUI(persona) {
  $('#chat-messages').innerHTML = `<div class="message assistant"><span class="message-label">HELIA</span><p>Hey ${esc(persona.name)}, I'm Helia. Ask me about anything, or tell me what you are working on today.</p></div>`;
  $('#interview-messages').innerHTML = '<div class="message assistant"><span class="message-label">INTERVIEWER / WELCOME</span><p id="interview-welcome"></p></div>';
  $('#interview-welcome').textContent = welcomeText(persona);
  $('#interview-pipeline-status').textContent = 'Ready · no pipeline run yet';
  $('#judge-result').textContent = 'No answer judged yet.';
  $('#extractor-result').textContent = 'No units extracted yet.';
  $('#coverage-percent').textContent = '0%';
  $('#coverage-bar').style.width = '0%';
  $('#coverage-items').innerHTML = '';
}

async function api(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...(options.headers || {}) } });
  const data = await response.json();
  if (response.status === 403 && data.error === 'login required' && state.session) {
    // The server no longer knows this session: go back to persona selection.
    sessionStorage.removeItem('kt-session');
    location.reload();
  }
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}

function addMessage(container, role, text, label, html = `<p>${esc(text)}</p>`) {
  const node = document.createElement('div');
  node.className = `message ${role}`;
  node.innerHTML = `<span class="message-label">${esc(label)}</span>${html}`;
  container.appendChild(node);
  container.scrollTop = container.scrollHeight;
}

function addTypingIndicator(container, label) {
  const node = document.createElement('div');
  node.className = 'message assistant typing';
  node.innerHTML = `<span class="message-label">${esc(label)}</span><p class="typing-dots" aria-label="Thinking"><span></span><span></span><span></span></p>`;
  container.appendChild(node);
  container.scrollTop = container.scrollHeight;
  return node;
}

function setStatus(text, ok = true) { $('#sidebar-status').textContent = text; $('#sidebar-status').previousElementSibling.classList.toggle('offline', !ok); }

async function loadPersonas() {
  const data = await api('/api/personas');
  $('#persona-list').innerHTML = data.personas.map((persona) => `<button type="button" class="persona-option" data-persona-id="${esc(persona.persona_id)}"><span class="persona-option-avatar">${esc(initials(persona.name))}</span><span class="persona-option-copy"><strong>${esc(persona.name)}</strong><small>${esc(persona.title)}</small><small>${esc(persona.organization)}</small></span><span class="persona-option-role">${persona.is_expert ? 'EXPERT' : 'LEARNER'}</span></button>`).join('');
}

async function login(personaId) {
  const button = document.querySelector(`[data-persona-id="${CSS.escape(personaId)}"]`);
  if (button) button.disabled = true;
  try {
    const session = await api('/api/login', { method: 'POST', body: JSON.stringify({ persona_id: personaId }) });
    state.session = session;
    sessionStorage.setItem('kt-session', JSON.stringify(session));
    await activate();
  } catch (error) {
    $('#login-error').textContent = error.message;
  } finally {
    if (button) button.disabled = false;
  }
}

async function activate() {
  if (!state.session) return;
  const persona = state.session.persona;
  const params = `?session_id=${encodeURIComponent(state.session.session_id)}`;
  try {
    const control = await api(`/api/control-plane${params}`);
    state.control = control;
    if (state.activeSessionId !== state.session.session_id) {
      resetSessionUI(persona);
      state.activeSessionId = state.session.session_id;
    }
    renderNav(control.nav);
    $('#login-view').hidden = true;
    $('#app-shell').hidden = false;
    $('#session-persona').textContent = `${persona.name} · ${persona.is_expert ? 'expert' : 'learner'}`;
    $('#session-name').textContent = persona.name;
    $('#session-details').textContent = `${persona.title} · ${persona.organization}${persona.is_expert ? ` · ${persona.expertise.join(', ')}` : ''}`;
    $('#interview-persona').textContent = `${persona.name} · ${persona.organization}`;
    $('#interview-welcome').textContent = welcomeText(persona);
    await refreshPageData();
    setView(persona.is_expert ? 'interview' : 'chat');
    setStatus('connected');
  } catch (error) {
    sessionStorage.removeItem('kt-session');
    state.session = null;
    $('#app-shell').hidden = true;
    $('#login-view').hidden = false;
    $('#login-error').textContent = 'Your session expired. Choose your persona again.';
    throw error;
  }
}

function renderNav(nav) {
  $('#nav-list').innerHTML = nav.map((item) => `<button type="button" class="nav-item" data-page="${esc(item.id)}"><span class="nav-icon">${esc(item.icon)}</span><span>${esc(item.label)}</span></button>`).join('');
  $$('.nav-item').forEach((button) => button.addEventListener('click', () => setView(button.dataset.page)));
}

function setView(page) {
  if (!state.control?.pages.includes(page)) page = 'chat';
  state.page = page;
  $$('.page').forEach((section) => { section.hidden = section.dataset.page !== page; });
  $$('.nav-item').forEach((button) => button.classList.toggle('active', button.dataset.page === page));
  const item = state.control.nav.find((entry) => entry.id === page);
  $('#page-kicker').textContent = item ? item.label.toUpperCase() : 'CONTROL PLANE';
  $('#page-title').textContent = item ? item.label : 'Chat with Helia';
  if (page === 'skills' || page === 'agents') refreshPageData();
  if (page === 'people') refreshPeople().catch((error) => setStatus(error.message, false));
  if (page === 'history') refreshHistory().catch((error) => setStatus(error.message, false));
  if (page === 'trace') refreshTrace().catch((error) => setStatus(error.message, false));

}
async function refreshPageData() {
  if (!state.session) return;
  const query = `?session_id=${encodeURIComponent(state.session.session_id)}`;
  try {
    const [skills, agents] = await Promise.all([api(`/api/skills${query}`), api(`/api/agents${query}`)]);
    renderSkills(skills.skills || []);
    renderAgents(agents.agents || []);
  } catch (error) { setStatus(error.message, false); }
}

async function refreshHistory() {
  const data = await api(`/api/history?session_id=${encodeURIComponent(state.session.session_id)}`);
  $('#history-list').innerHTML = data.messages.length ? data.messages.map((message) => `<article class="history-row ${esc(message.role)}"><span class="message-label">${esc(message.mode || 'chat')} / ${esc(message.role)}</span><p>${esc(message.content)}</p><small>${esc(message.created_at)}</small></article>`).join('') : '<div class="empty">No messages in this session yet.</div>';
}

async function refreshTrace() {
  const data = await api(`/api/trace?session_id=${encodeURIComponent(state.session.session_id)}`);
  const interview = data.interview || {};
  const claimCount = data.claims?.length || 0;
  $('#trace-summary').innerHTML = `<div class="info-card"><span class="kicker">INTERVIEW</span><h3>${esc(interview.turn || 0)} turns</h3><p>${esc((interview.open_gaps || []).length)} open gaps · ${esc((interview.covered || []).length)} covered areas</p></div><div class="info-card"><span class="kicker">CLAIMS</span><h3>${claimCount}</h3><p>Candidate claims extracted in this session</p></div>`;
  const policy = (data.policy || []).map((item) => `<span class="coverage-item done">✓ ${esc(item)}</span>`).join('');
  $('#trace-list').innerHTML = `<div class="trace-policy">${policy}</div>`;
}

async function sendChat(mode, input, stream, button) {
  const message = input.value.trim();
  if (!message || !state.session) return;
  input.value = ''; button.disabled = true;
  if (mode === 'interview') { $('#interview-pipeline-status').textContent = 'Interviewer is thinking of the next natural follow-up…'; $('#interview-pipeline-status').classList.add('active'); }
  addMessage(stream, 'user', message, mode === 'interview' ? 'EXPERT / INPUT' : 'LEARNER / INPUT');
  const typing = addTypingIndicator(stream, mode === 'interview' ? 'INTERVIEWER / THINKING' : 'HELIA / THINKING');
  try {
    if (mode === 'interview') $('#interview-pipeline-status').textContent = 'Interviewer → selecting the next probe';
    const data = await api('/api/chat', { method: 'POST', body: JSON.stringify({ session_id: state.session.session_id, message, mode }) });
    typing.remove();
    const waiting = data.analysis?.stage === 'waiting_to_start';
    if (mode === 'interview' && !waiting) $('#interview-pipeline-status').textContent = 'Judge → checking value · Extractor → preserving evidence · Coverage → updating gaps';
    if (mode === 'interview') addMessage(stream, 'assistant', data.answer, waiting ? 'INTERVIEWER / WELCOME' : 'INTERVIEWER / NEXT PROBE');
    else addMessage(stream, 'assistant', '', 'HELIA', `<div class="markdown">${renderMarkdown(data.answer)}</div>`);
    renderSignals(data.analysis || {});
    if (mode === 'interview') $('#interview-pipeline-status').textContent = waiting ? 'Waiting · say “let’s start” to begin the interview' : 'Complete · interviewer, judge, extractor, and coverage updated';
  } catch (error) { typing.remove(); addMessage(stream, 'assistant', error.message, 'SYSTEM'); if (mode === 'interview') $('#interview-pipeline-status').textContent = `Pipeline error · ${error.message}`; }
  finally { button.disabled = false; }
}

function renderSignals(analysis) {
  if (analysis.judge) $('#judge-result').innerHTML = `<strong>${analysis.judge.learn ? 'Retain for review' : 'Low-value signal'}</strong><br>${esc(analysis.judge.reason)}<br><span class="tag">${esc(analysis.judge.score)}</span>`;
  if (analysis.extracted_claims?.length) $('#extractor-result').innerHTML = analysis.extracted_claims.map((claim) => `<p><b>${esc(claim.kind)}</b> · ${esc(claim.text)}</p>`).join('');
  if (analysis.coverage) {
    const done = analysis.coverage.covered || []; const open = analysis.coverage.open_gaps || []; const total = done.length + open.length; const percent = total ? Math.round(done.length / total * 100) : 0;
    $('#coverage-percent').textContent = `${percent}%`; $('#coverage-bar').style.width = `${percent}%`; $('#coverage-items').innerHTML = [...done.map((item) => `<span class="coverage-item done">✓ ${esc(item)}</span>`), ...open.map((item) => `<span class="coverage-item">○ ${esc(item)}</span>`)].join('');
  }
}

async function refreshPeople() {
  const data = await api(`/api/people?session_id=${encodeURIComponent(state.session.session_id)}`);
  $('#people-list').innerHTML = data.people.map((person) => `<article class="resource-row"><span class="resource-icon">♙</span><span><strong>${esc(person.name)}</strong><small>${esc(person.title)} · ${esc(person.organization)}</small></span><span class="resource-state">${person.is_expert ? 'EXPERT' : 'BASIC'}</span></article>`).join('');
}

async function uploadSession(files, statusId) {
  if (!files.length || !state.session) return;
  const body = new FormData(); body.append('session_id', state.session.session_id); [...files].forEach((file) => body.append('files', file));
  try { const data = await fetch('/api/session-upload', { method: 'POST', body }).then(async (response) => { const value = await response.json(); if (!response.ok) throw new Error(value.error); return value; }); $(statusId).textContent = `${data.uploaded.length} temporary file${data.uploaded.length === 1 ? '' : 's'} attached · not training`; }
  catch (error) { $(statusId).textContent = error.message; }
}

function renderSkills(skills) {
  $('#skills-list').innerHTML = skills.map((skill) => `<button type="button" class="resource-row" data-skill-id="${esc(skill.skill_id)}"><span class="resource-icon">✦</span><span><strong>${esc(skill.name)}</strong><small>${esc(skill.description || '')}</small></span><span class="resource-state">${skill.enabled ? 'ON' : 'OFF'}</span></button>`).join('') || '<div class="empty">No skills registered.</div>';
  $$('.resource-row').forEach((row) => row.addEventListener('click', async () => { const skill = skills.find((item) => item.skill_id === row.dataset.skillId); if (!skill) return; $('#skill-id').value = skill.skill_id; $('#skill-name').value = skill.name; $('#skill-description').value = skill.description || ''; $('#skill-enabled').checked = skill.enabled; try { const raw = await fetch(`/api/skills?session_id=${encodeURIComponent(state.session.session_id)}`).then((response) => response.json()); const full = raw.skills.find((item) => item.skill_id === skill.skill_id); $('#skill-content').value = full?.content || ''; } catch (_) {} }));
}

let activeAgent = null;

function renderAgents(agents) {
  $('#agents-list').innerHTML = agents.map((agent) => {
    const custom = agent.kind === 'custom'
      ? `<details class="agent-instructions"><summary>Instructions</summary><p>${esc(agent.instructions)}</p></details><div class="agent-actions"><button type="button" class="small-button" data-agent-use="${esc(agent.agent_id)}">Use</button><button type="button" class="small-button" data-agent-delete="${esc(agent.agent_id)}">Delete</button></div>`
      : '';
    return `<article class="agent-card ${esc(agent.kind)}"><div class="agent-symbol">◇</div><div><span class="agent-kind">${esc(agent.kind)}</span><h3>${esc(agent.name)}</h3><p>${esc(agent.role)}</p><div class="agent-tags">${agent.capabilities.map((capability) => `<span>${esc(capability)}</span>`).join('')}</div>${custom}</div></article>`;
  }).join('');
  $$('[data-agent-use]').forEach((button) => button.addEventListener('click', () => openAgentChat(agents.find((agent) => agent.agent_id === button.dataset.agentUse))));
  $$('[data-agent-delete]').forEach((button) => button.addEventListener('click', () => deleteAgent(button.dataset.agentDelete)));
}

function openAgentChat(agent) {
  activeAgent = agent;
  $('#agent-chat-name').textContent = agent.name;
  $('#agent-chat-messages').innerHTML = '';
  addMessage($('#agent-chat-messages'), 'assistant', agent.role || 'Ready when you are.', `${agent.name.toUpperCase()} / READY`);
  $('#agent-chat').hidden = false;
  $('#agent-chat').scrollIntoView({ behavior: 'smooth', block: 'start' });
  $('#agent-chat-input').focus();
}

async function sendAgentMessage() {
  const message = $('#agent-chat-input').value.trim();
  if (!message || !activeAgent) return;
  const stream = $('#agent-chat-messages');
  $('#agent-chat-input').value = '';
  $('#agent-chat-send').disabled = true;
  addMessage(stream, 'user', message, 'YOU');
  const typing = addTypingIndicator(stream, `${activeAgent.name.toUpperCase()} / THINKING`);
  try {
    const data = await api('/api/agents/run', { method: 'POST', body: JSON.stringify({ session_id: state.session.session_id, agent_id: activeAgent.agent_id, message }) });
    typing.remove();
    addMessage(stream, 'assistant', '', activeAgent.name.toUpperCase(), `<div class="markdown">${renderMarkdown(data.answer)}</div>`);
  } catch (error) {
    typing.remove();
    addMessage(stream, 'assistant', error.message, 'SYSTEM');
  } finally { $('#agent-chat-send').disabled = false; }
}

async function deleteAgent(agentId) {
  if (!confirm('Delete this agent?')) return;
  try {
    await api('/api/agents/delete', { method: 'POST', body: JSON.stringify({ session_id: state.session.session_id, agent_id: agentId }) });
    if (activeAgent?.agent_id === agentId) { activeAgent = null; $('#agent-chat').hidden = true; }
    await refreshPageData();
  } catch (error) { $('#agent-status').textContent = error.message; }
}

$('#persona-list').addEventListener('click', (event) => { const button = event.target.closest('.persona-option'); if (button) login(button.dataset.personaId); });
$('#logout-btn').addEventListener('click', () => { sessionStorage.removeItem('kt-session'); location.reload(); });
$('#chat-send').addEventListener('click', () => sendChat('learner', $('#chat-input'), $('#chat-messages'), $('#chat-send')));
$('#chat-input').addEventListener('keydown', (event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); $('#chat-send').click(); } });
$('#interview-send').addEventListener('click', () => sendChat('interview', $('#interview-input'), $('#interview-messages'), $('#interview-send')));
$('#interview-input').addEventListener('keydown', (event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); $('#interview-send').click(); } });
$('#chat-attach').addEventListener('click', () => $('#chat-file').click()); $('#chat-file').addEventListener('change', (event) => uploadSession(event.target.files, '#chat-upload-status'));
$('#interview-attach').addEventListener('click', () => $('#interview-file').click()); $('#interview-file').addEventListener('change', (event) => uploadSession(event.target.files, '#interview-upload-status'));
$('#new-skill').addEventListener('click', () => { $('#skill-form').reset(); $('#skill-id').value = ''; $('#skill-enabled').checked = true; });
$('#skill-form').addEventListener('submit', async (event) => { event.preventDefault(); try { await api('/api/skills', { method: 'POST', body: JSON.stringify({ session_id: state.session.session_id, skill_id: $('#skill-id').value || undefined, name: $('#skill-name').value, description: $('#skill-description').value, content: $('#skill-content').value, enabled: $('#skill-enabled').checked }) }); $('#skill-status').textContent = 'Saved'; await refreshPageData(); } catch (error) { $('#skill-status').textContent = error.message; } });
$('#agent-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  $('#agent-status').textContent = 'Creating agent…';
  $('#agent-create').disabled = true;
  try {
    const data = await api('/api/agents', { method: 'POST', body: JSON.stringify({ session_id: state.session.session_id, name: $('#agent-name').value, description: $('#agent-description').value, request: $('#agent-request').value }) });
    $('#agent-form').reset();
    $('#agent-status').textContent = `${data.agent.name} created. Press Use on its card to try it.`;
    await refreshPageData();
  } catch (error) { $('#agent-status').textContent = error.message; } finally { $('#agent-create').disabled = false; }
});
$('#agent-chat-send').addEventListener('click', sendAgentMessage);
$('#agent-chat-input').addEventListener('keydown', (event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); sendAgentMessage(); } });
$('#agent-chat-close').addEventListener('click', () => { activeAgent = null; $('#agent-chat').hidden = true; });
$('#history-refresh').addEventListener('click', () => refreshHistory().catch((error) => setStatus(error.message, false)));
$('#trace-refresh').addEventListener('click', () => refreshTrace().catch((error) => setStatus(error.message, false)));
$('#person-form').addEventListener('submit', async (event) => { event.preventDefault(); try { await api('/api/people', { method: 'POST', body: JSON.stringify({ session_id: state.session.session_id, name: $('#person-name').value, title: $('#person-title').value, organization: $('#person-organization').value, is_expert: $('#person-expert').value === 'true', expertise: $('#person-expertise').value.split(',').map((item) => item.trim()).filter(Boolean), persona_file: $('#person-file').value }) }); $('#person-status').textContent = 'Person added'; $('#person-form').reset(); await refreshPeople(); } catch (error) { $('#person-status').textContent = error.message; } });

const inlineMarkdown = (text) => esc(text).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/`(.+?)`/g, '<code>$1</code>');

function renderMarkdown(markdown) {
  const inline = inlineMarkdown;
  const html = [];
  let list = null;
  const closeList = () => { if (list) { html.push(`</${list}>`); list = null; } };
  for (const line of markdown.split('\n')) {
    let match;
    if ((match = line.match(/^(#{1,4})\s+(.*)$/))) { closeList(); const level = Math.min(match[1].length + 1, 5); html.push(`<h${level}>${inline(match[2])}</h${level}>`); }
    else if ((match = line.match(/^\s*[-*•]\s+(.*)$/))) { if (list !== 'ul') { closeList(); html.push('<ul>'); list = 'ul'; } html.push(`<li>${inline(match[1])}</li>`); }
    else if ((match = line.match(/^\s*\d+[.)]\s+(.*)$/))) { if (list !== 'ol') { closeList(); html.push('<ol>'); list = 'ol'; } html.push(`<li>${inline(match[1])}</li>`); }
    else if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { closeList(); html.push('<hr>'); }
    else if (!line.trim()) closeList();
    else { closeList(); html.push(`<p>${inline(line)}</p>`); }
  }
  closeList();
  return html.join('');
}

function showDeck(root, deck) {
  const slides = deck.slides;
  let index = 0;
  root.innerHTML = '<div class="deck"><div class="deck-stage" tabindex="0" title="Click or press → for the next slide"></div>'
    + '<div class="deck-controls"><button type="button" class="small-button" data-prev>‹ Previous</button><span class="deck-count"></span><button type="button" class="small-button" data-next>Next ›</button><button type="button" class="small-button" data-full>Full screen</button></div>'
    + '<div class="deck-notes"><span class="kicker">SPEAKER NOTES</span><p></p></div></div>';
  const stage = root.querySelector('.deck-stage');
  const show = (target) => {
    index = Math.max(0, Math.min(slides.length - 1, target));
    const slide = slides[index];
    // Same shrink steps as the PowerPoint, so long slides fit the same way.
    const chars = slide.items.reduce((sum, [, text]) => sum + text.length, 0);
    const size = chars < 450 ? 2.1 : chars < 650 ? 1.9 : chars < 850 ? 1.65 : 1.45;
    let body = '';
    let inList = false;
    for (const [kind, text] of slide.items) {
      if (kind === 'bullet' && !inList) { body += '<ul>'; inList = true; }
      if (kind !== 'bullet' && inList) { body += '</ul>'; inList = false; }
      body += kind === 'bullet' ? `<li>${inlineMarkdown(text)}</li>` : `<p>${inlineMarkdown(text)}</p>`;
    }
    if (inList) body += '</ul>';
    stage.innerHTML = `<div class="deck-slide"><h2>${inlineMarkdown(slide.title)}</h2><span class="deck-accent"></span><div class="deck-body" style="font-size:${size}cqw">${body}</div><span class="deck-number">${index + 1}</span></div>`;
    root.querySelector('.deck-count').textContent = `Slide ${index + 1} of ${slides.length}`;
    root.querySelector('.deck-notes p').innerHTML = slide.notes.length ? slide.notes.map(inlineMarkdown).join('<br>') : 'No speaker notes for this slide.';
    root.querySelector('[data-prev]').disabled = index === 0;
    root.querySelector('[data-next]').disabled = index === slides.length - 1;
  };
  root.querySelector('[data-prev]').addEventListener('click', () => show(index - 1));
  root.querySelector('[data-next]').addEventListener('click', () => show(index + 1));
  root.querySelector('[data-full]').addEventListener('click', () => { stage.requestFullscreen?.(); stage.focus(); });
  stage.addEventListener('click', () => show(index + 1));
  stage.addEventListener('keydown', (event) => {
    if (['ArrowRight', 'PageDown', ' '].includes(event.key)) { event.preventDefault(); show(index + 1); }
    if (['ArrowLeft', 'PageUp'].includes(event.key)) { event.preventDefault(); show(index - 1); }
  });
  show(0);
}

// What each studio format produces: slides become a PowerPoint, audio formats a recording,
// quizzes/scenarios/games are played in the page, everything else becomes a PDF.
const FILE_LABELS = { slides: 'Download PowerPoint', audio_lesson: 'Download audio', podcast: 'Download audio' };
const AUDIO_FORMATS = new Set(['audio_lesson', 'podcast']);
const PLAYERS = { quiz: playQuiz, branching_scenario: playScenario, knowledge_game: playGame };

function markdownPreview(markdown) {
  // Decks get one card per slide.
  const unit = /^##\s+(?:Slide|Question|Round)\b/;
  return markdown.split(/^(?=##\s+(?:Slide|Question|Round)\b)/m)
    .map((section) => (unit.test(section) ? `<section class="output-section">${renderMarkdown(section)}</section>` : renderMarkdown(section)))
    .join('');
}

async function exportOutput(data) {
  const response = await fetch('/api/learning-output/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ session_id: state.session.session_id, output_type: data.output_type, title: data.title, content: data.content }) });
  if (!response.ok) throw new Error((await response.json()).error || `Request failed (${response.status})`);
  const filename = (response.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'helia-output';
  return { url: URL.createObjectURL(await response.blob()), filename };
}

function saveFile(file) {
  Object.assign(document.createElement('a'), { href: file.url, download: file.filename }).click();
}

async function renderLearningOutput(data) {
  const audio = AUDIO_FORMATS.has(data.output_type);
  const play = PLAYERS[data.output_type];
  const experts = data.experts.length ? `Experts: ${data.experts.join(', ')}` : 'No expert interviews captured yet';
  const documents = data.documents.length ? `Documents: ${data.documents.join(', ')}` : 'No MaRisk passages matched';
  $('#output-result').innerHTML = (audio ? '<div id="output-audio" class="output-audio"><p class="typing-dots" aria-label="Recording"><span></span><span></span><span></span></p><small>Recording the audio…</small></div>' : '')
    + (play ? '<div id="output-play"></div>' : data.deck ? '<div id="output-deck"></div>' : markdownPreview(data.content))
    + `<div class="output-actions"><button type="button" id="output-download" class="primary-button">${FILE_LABELS[data.output_type] || 'Download PDF'}</button></div>`
    + `<footer class="output-sources">${esc(experts)} · ${esc(documents)}</footer>`;
  if (play) play($('#output-play'), data.data);
  if (data.deck) showDeck($('#output-deck'), data.deck);
  const button = $('#output-download');
  let file = null;
  const getFile = async () => {
    file = file || await exportOutput(data);
    return file;
  };
  button.addEventListener('click', async () => {
    button.disabled = true;
    try { saveFile(await getFile()); } catch (error) { $('#output-status').textContent = error.message; } finally { button.disabled = false; }
  });
  if (!audio) return; // shown in the page; the file is only created when the button is pressed
  button.disabled = true;
  try {
    $('#output-audio').innerHTML = `<audio controls src="${(await getFile()).url}"></audio>`;
  } catch (error) {
    $('#output-audio').innerHTML = '';
    $('#output-status').textContent = error.message;
  } finally { button.disabled = false; }
}

function feedbackLine(root, html) {
  const feedback = root.querySelector('.play-feedback');
  feedback.hidden = false;
  feedback.innerHTML = html;
  return feedback;
}

function revealAnswer(scope, button, answer) {
  scope.querySelectorAll('[data-option]').forEach((option) => { option.disabled = true; option.classList.toggle('correct', Number(option.dataset.option) === answer); });
  if (Number(button.dataset.option) !== answer) button.classList.add('wrong');
  return Number(button.dataset.option) === answer;
}

function optionButtons(options) {
  return `<div class="play-options">${options.map((option, index) => `<button type="button" class="play-option" data-option="${index}">${esc(option)}</button>`).join('')}</div>`;
}

function playQuiz(root, quiz) {
  let score = 0;
  let answered = 0;
  const total = quiz.questions.length;
  root.innerHTML = `<h3>${esc(quiz.title || 'Quiz')}</h3>`
    + quiz.questions.map((question, index) => `<section class="output-section" data-question="${index}"><h4>Question ${index + 1} of ${total}</h4><p>${esc(question.question)}</p>${optionButtons(question.options)}<p class="play-feedback" hidden></p></section>`).join('')
    + `<p class="play-score">Score: 0 / ${total}</p>`;
  root.querySelectorAll('[data-question]').forEach((section) => section.querySelectorAll('[data-option]').forEach((button) => button.addEventListener('click', () => {
    const question = quiz.questions[section.dataset.question];
    const right = revealAnswer(section, button, question.answer);
    score += right ? 1 : 0;
    answered += 1;
    feedbackLine(section, `<strong>${right ? 'Correct.' : 'Not quite.'}</strong> ${esc(question.explanation || '')}${question.source ? ` <small>[${esc(question.source)}]</small>` : ''}`);
    root.querySelector('.play-score').textContent = `${answered === total ? 'Final score' : 'Score'}: ${score} / ${total}`;
  })));
}

function playScenario(root, scenario) {
  const show = (nodeId) => {
    const node = scenario.nodes[nodeId];
    const ending = !node.choices.length;
    root.innerHTML = `<h3>${esc(scenario.title || 'Scenario')}</h3>`
      + (nodeId === scenario.start ? `<p class="play-intro">${esc(scenario.situation || '')}</p>` : '')
      + `<section class="output-section">${ending ? `<span class="play-outcome ${esc(node.outcome || 'mixed')}">${esc((node.outcome || 'outcome').toUpperCase())}</span>` : ''}<p>${esc(node.text)}</p>`
      + `<div class="play-options">${ending ? '<button type="button" class="play-option" data-restart>Play again</button>' : node.choices.map((choice, index) => `<button type="button" class="play-option" data-choice="${index}">${esc(choice.label)}</button>`).join('')}</div>`
      + '<p class="play-feedback" hidden></p></section>';
    root.querySelector('[data-restart]')?.addEventListener('click', () => show(scenario.start));
    root.querySelectorAll('[data-choice]').forEach((button) => button.addEventListener('click', () => {
      const choice = node.choices[button.dataset.choice];
      root.querySelectorAll('[data-choice]').forEach((option) => { option.disabled = true; });
      button.classList.add('chosen');
      feedbackLine(root, `${esc(choice.feedback || '')} <button type="button" class="small-button" data-next>Continue</button>`).querySelector('[data-next]').addEventListener('click', () => show(choice.next));
    }));
  };
  show(scenario.start);
}

function playGame(root, game) {
  const challenges = game.rounds.flatMap((round, roundIndex) => round.challenges.map((challenge) => ({ ...challenge, round: `Round ${roundIndex + 1}: ${round.name || ''}` })));
  const maxScore = challenges.reduce((sum, challenge) => sum + (Number(challenge.points) || 10), 0);
  let index = 0;
  let score = 0;
  const show = () => {
    if (index >= challenges.length) {
      root.innerHTML = `<h3>${esc(game.title || 'Game')}</h3><section class="output-section"><h4>Final score: ${score} / ${maxScore}</h4><p>${esc(game.debrief || '')}</p><div class="play-options"><button type="button" class="play-option" data-restart>Play again</button></div></section>`;
      root.querySelector('[data-restart]').addEventListener('click', () => { index = 0; score = 0; show(); });
      return;
    }
    const challenge = challenges[index];
    const points = Number(challenge.points) || 10;
    let hinted = false;
    root.innerHTML = `<h3>${esc(game.title || 'Game')}</h3>${index === 0 ? `<p class="play-intro">${esc(game.rules || '')}</p>` : ''}`
      + `<section class="output-section"><span class="agent-kind">${esc(challenge.round)} · Challenge ${index + 1} of ${challenges.length} · ${points} points · Score ${score}</span><p>${esc(challenge.prompt)}</p>${optionButtons(challenge.options)}`
      + '<button type="button" class="small-button" data-hint>Hint (halves the points)</button><p class="play-feedback" hidden></p></section>';
    root.querySelector('[data-hint]').addEventListener('click', (event) => { hinted = true; event.currentTarget.disabled = true; feedbackLine(root, `Hint: ${esc(challenge.hint || 'No hint for this one.')}`); });
    root.querySelectorAll('[data-option]').forEach((button) => button.addEventListener('click', () => {
      const right = revealAnswer(root, button, challenge.answer);
      const earned = right ? (hinted ? Math.round(points / 2) : points) : 0;
      score += earned;
      root.querySelector('[data-hint]').disabled = true;
      feedbackLine(root, `<strong>${right ? `Correct! +${earned} points.` : 'Not quite.'}</strong> <button type="button" class="small-button" data-next>${index + 1 < challenges.length ? 'Next challenge' : 'See results'}</button>`).querySelector('[data-next]').addEventListener('click', () => { index += 1; show(); });
    }));
  };
  show();
}

let selectedOutput = 'slides';
$$('.output-card').forEach((card) => card.addEventListener('click', () => { selectedOutput = card.dataset.output; $$('.output-card').forEach((item) => item.classList.toggle('selected', item === card)); }));
$('#output-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const result = $('#output-result');
  result.hidden = false;
  result.innerHTML = '<p class="typing-dots" aria-label="Creating"><span></span><span></span><span></span></p>';
  $('#output-status').textContent = 'Creating…';
  $('#output-create').disabled = true;
  const title = $('.output-card.selected strong').textContent;
  try {
    const data = await api('/api/learning-output', { method: 'POST', body: JSON.stringify({ session_id: state.session.session_id, output_type: selectedOutput, request: $('#output-input').value }) });
    $('#output-status').textContent = '';
    await renderLearningOutput({ ...data, title });
  } catch (error) {
    result.hidden = true;
    $('#output-status').textContent = error.message;
  } finally { $('#output-create').disabled = false; }
});

function initSpace() { const canvas = $('#space'); const context = canvas.getContext('2d'); const dots = Array.from({ length: 55 }, () => ({ x: Math.random() * innerWidth, y: Math.random() * innerHeight, r: Math.random() * 1.3 + .2 })); const resize = () => { canvas.width = innerWidth * devicePixelRatio; canvas.height = innerHeight * devicePixelRatio; context.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0); }; resize(); addEventListener('resize', resize); const frame = () => { context.clearRect(0, 0, innerWidth, innerHeight); context.fillStyle = 'rgba(116,217,240,.35)'; dots.forEach((dot) => { context.beginPath(); context.arc(dot.x, dot.y, dot.r, 0, Math.PI * 2); context.fill(); }); requestAnimationFrame(frame); }; frame(); }

async function boot() { initSpace(); try { await loadPersonas(); const saved = JSON.parse(sessionStorage.getItem('kt-session') || 'null'); if (saved?.session_id) { state.session = saved; await activate(); } } catch (error) { $('#login-error').textContent = error.message; } }
boot();
