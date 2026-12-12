'use strict';
const state = { tab: 'atlas', sort: 'name', tags: new Set(), mode: 'tags', group: null, member: null, selected: null, peers: [] };
let catalog, byId, yearList;
const timingLabels = {first_reviewed: '投稿至外审后首轮决定', acceptance: '投稿至录用'};
const year = () => Number($('year').value);
const archive = j => el(j.article_count);
const tagsFor = j => Object.keys(j.tags).map(k => '<span class="tiny">' + esc(catalog.tags[k]) + '</span>').join(' ');
const titleButton = (j, attr) => '<button class="journal-link" ' + attr + '="' + esc(j.id) + '">' + esc(displayName(j)) + '</button>';
const secondary = j => [j.title_zh, j.short].find(t => t && t !== displayName(j));
const on = (id, type, action) => $(id).addEventListener(type, action);
function options(id, values, first) {
    $(id).innerHTML = (first ? opt('', first) : '') + values.map(s => opt(s, s)).join('');
}
function yearFields(y) {
    return {
        jif: catalog.journals.some(j => j.metrics.some(m => m.year === y)),
        jcr: catalog.journals.some(j => j.ranks.some(r => r.year === y))
    };
}
function changeYear(y) {
    $('year').value = $('compare-year').value = String(y);
    const fields = yearFields(y);
    const subjects = new Set(catalog.journals.flatMap(j => j.ranks.filter(r => r.year === y).map(r => r.subject)));
    options('subject', [...subjects].sort(), '全部公开学科');
    $('quartile').value = $('jif-min').value = $('jif-max').value = '';
    $('include-unknown').checked = false;
    $('subject-wrap').hidden = $('quartile-wrap').hidden = !fields.jcr;
    $('min-wrap').hidden = $('max-wrap').hidden = !fields.jif;
    if (!fields.jif && state.sort === 'jif') state.sort = 'name';
}
function ranks(j, y, subject = '') {
    return j.ranks.filter(r => r.year === y && (!subject || r.subject === subject));
}
function matches(j, tokens, exact) {
    const text = [j.title, j.title_en, j.title_zh, j.short, j.display_alias, j.scope, j.brand, j.publisher_group,
        ...j.issns, ...j.issns.map(s => s.replace('-', '')), ...j.topics, ...Object.keys(j.tags).map(k => catalog.tags[k])].join(' ').normalize('NFKC').toLowerCase();
    if (exact && j.id !== exact.id || tokens.some(t => !text.includes(t))) return false;
    if ($('topic').value && !j.topics.includes($('topic').value)) return false;
    const tags = [...state.tags];
    if (tags.length && !($('tag-mode').value === 'all' ? tags.every(t => t in j.tags) : tags.some(t => t in j.tags))) return false;
    const unknown = $('include-unknown').checked, subject = $('subject').value, q = $('quartile').value;
    if (q || subject) {
        const items = ranks(j, year(), subject);
        if (!items.length ? !unknown : q && !items.some(r => 'Q' + r.quartile === q)) return false;
    }
    const low = $('jif-min').value, high = $('jif-max').value;
    if (low !== '' || high !== '') {
        const value = metrics(j, year(), '').jif;
        if (value === null) return unknown;
        if (low !== '' && value < +low || high !== '' && value > +high) return false;
    }
    return true;
}
function sortable(key, label) {
    const active = state.sort === key ? ' aria-sort="' + (key === 'name' ? 'ascending' : 'descending') + '"' : '';
    return '<th scope="col"' + active + '><button data-sort="' + key + '">' + label + '</button></th>';
}
function atlas() {
    const q = $('query').value.trim().normalize('NFKC').toLowerCase();
    const exact = q && catalog.journals.find(j => j.display_alias && j.display_alias.toLowerCase() === q);
    const list = sortJournals(catalog.journals.filter(j => matches(j, q.split(/\s+/).filter(Boolean), exact)), state.sort, year());
    if (!list.some(j => j.id === state.selected)) state.selected = list[0]?.id;
    $('result-count').textContent = list.length + ' / ' + catalog.journals.length + ' 本';
    $('tag-buttons').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(state.tags.has(b.dataset.tag))));
    const f = yearFields(year());
    $('head').innerHTML = '<tr>' + sortable('name','期刊') + '<th>贡献取向</th>' + (f.jcr ? '<th>JCR</th>' : '') +
        (f.jif ? sortable('jif','JIF') : '') + sortable('archive','Zotero存档') + '<th>Nature Index</th><th class="timing-col">外审后首决（天）</th><th class="timing-col">投稿至录用（天）</th><th>出版方</th></tr>';
    $('results').innerHTML = list.map(j => '<tr class="' + (j.id === state.selected ? 'selected-row' : '') + '"><td>' +
        titleButton(j,'data-id') + (secondary(j) ? '<small class="cell-note">' + esc(secondary(j)) + '</small>' : '') + '</td><td>' + tagsFor(j) +
        '</td>' + (f.jcr ? '<td>' + el([...new Set(ranks(j,year(),$('subject').value).map(r => 'Q' + r.quartile))].join(' / ')) + '</td>' : '') +
        (f.jif ? '<td>' + el(metrics(j, year(), '').jif) + '</td>' : '') + '<td>' + archive(j) + '</td><td>' + el(j.nature_index) +
        '</td><td>' + timeCell(j,'first_reviewed') + '</td><td>' + timeCell(j,'acceptance') + '</td><td>' + el(j.publisher_group) + '</td></tr>').join('') ||
        '<tr><td colspan="9" class="empty">没有匹配的期刊。</td></tr>';
    if (state.tab === 'atlas') details(state.selected);
}
function details(id) {
    const j = byId.get(id);
    if (!j) { $('detail').innerHTML = '<p class="empty">选择期刊后可查看详情。</p>'; return; }
    const timing = Object.entries(timingLabels).map(([k, label]) => '<p><b>' + label + '（天）</b></p>' + timeCell(j,k) +
        ' ' + sourceLink(j.times[k]?.url,'统计来源')).join('');
    const metric = j.metrics.filter(m => m.year === year()).map(m => '<p>JIF ' + m.year + ' · ' + el(m.jif) + ' ' + sourceLink(m.source,'来源') + '</p>').join('');
    const rank = ranks(j,year()).map(r => '<p>' + esc(r.year + ' · ' + r.subject + ' Q' + r.quartile) + ' ' + sourceLink(r.source,'来源') + '</p>').join('');
    $('detail').innerHTML = '<h3 class="detail-title">' + esc(displayName(j)) + '</h3><p class="subtle">' +
        esc([...new Set([secondary(j), j.brand])].filter(Boolean).join(' · ')) + '</p>' +
        '<div class="detail-block"><h4>收稿范围与贡献</h4><p>' + el(j.scope,'待核实') + '</p><p>' + tagsFor(j) + '</p>' +
        sourceLink(j.evidence,'范围依据') + '</div><div class="detail-block"><h4>出版方</h4><p>' + el([...new Set([j.publisher_group,j.brand])].filter(Boolean).join(' · ')) + '</p>' +
        sourceLink(j.submission,'投稿与作者指南') + '</div><div class="detail-block"><h4>审稿时长</h4>' + timing + '</div>' +
        '<div class="detail-block"><h4>Zotero存档</h4><p>' + archive(j) + (j.article_count == null ? '' : ' 篇') + ' · 统计日期 ' + el(catalog.statistics_date) + '</p></div>' +
        (j.topics.length ? '<div class="detail-block"><h4>期刊领域与主题</h4>' + esc(j.topics.join('、')) + '</div>' : '') +
        (metric || rank ? '<div class="detail-block"><h4>公开年度指标</h4>' + metric + rank + '</div>' : '') +
        '<div class="page-actions"><button data-peer="' + esc(j.id) + '">' + (state.peers.includes(j.id) ? '查看比较' : '加入比较') + '</button></div>';
}
function groups() {
    const gs = [...(state.mode === 'tags' ? catalog.groups : catalog.publishers)].sort((a,b) => b.members.length - a.members.length || pinyinOrder.compare(a.label,b.label));
    $('group-summary').textContent = gs.length + ' 组 · 覆盖 ' + new Set(gs.flatMap(g => g.members)).size + ' 本期刊';
    document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed',String(b.dataset.mode === state.mode)));
    $('group-buttons').innerHTML = gs.map(g => '<button class="group-tile" aria-expanded="' + (state.group === g.id) + '" data-group="' + esc(g.id) + '"><span>' + esc(g.label) + '</span><b>' + g.members.length + '</b></button>').join('');
    const group = gs.find(g => g.id === state.group);
    $('group-card').hidden = !group;
    $('group-detail-slot').hidden = !state.member;
    $('members').innerHTML = '';
    if (!group) return;
    $('group-title').textContent = group.label;
    $('member-count').textContent = group.members.length + ' 本期刊';
    $('members').innerHTML = group.members.map(id => byId.get(id)).sort(compareNames).map(j => '<tr><td>' + titleButton(j,'data-member') +
        '</td><td>' + el(j.brand) + '</td><td>' + archive(j) + '</td></tr>').join('');
    if (state.tab === 'clusters' && state.member) details(state.member);
}
function comparison() {
    const peers = state.peers.map(id => byId.get(id)), y = year(), fields = yearFields(y);
    const rows = [['收稿范围',j=>el(j.scope)],['贡献取向',tagsFor],['出版集团 / 品牌',j=>el([...new Set([j.publisher_group,j.brand])].filter(Boolean).join(' · '))],
        ['外审后首决（天）',j=>timeCell(j,'first_reviewed')],['投稿至录用（天）',j=>timeCell(j,'acceptance')],['期刊领域与主题',j=>el(j.topics.join('、'))],
        ['Nature Index',j=>el(j.nature_index)],['Zotero存档 · '+(catalog.statistics_date || '未统计'),archive]];
    if (fields.jif) rows.push(['JIF · ' + y,j=>el(metrics(j,y,'').jif)]);
    if (fields.jcr) rows.push(['JCR 学科分区 · ' + y,j=>el(ranks(j,y).map(r=>r.subject+' Q'+r.quartile).join(' / '))]);
    rows.push(['收稿范围来源',j=>sourceLink(j.evidence,'查看来源') || '—']);
    $('compare-chips').innerHTML = peers.map(j=>'<button class="chip" data-remove="' + esc(j.id) + '">' + esc(displayName(j)) + ' ×</button>').join('');
    $('comparison').innerHTML = peers.length ? '<table><thead><tr><th>比较项</th>'+peers.map(j=>'<th>'+esc(displayName(j))+'</th>').join('')+
        '</tr></thead><tbody>'+rows.map(([label,render])=>'<tr><th>'+esc(label)+'</th>'+peers.map(j=>'<td>'+render(j)+'</td>').join('')+'</tr>').join('')+
        '</tbody></table>' : '<p class="empty">选择期刊并加入比较。</p>';
}
function showTab(tab) {
    state.tab = ['atlas','clusters','compare'].includes(tab) ? tab : 'atlas';
    document.querySelectorAll('main > .view').forEach(s => s.hidden = s.id !== state.tab);
    document.querySelectorAll('[data-tab]').forEach(b => {if (b.dataset.tab === state.tab) b.setAttribute('aria-current','page'); else b.removeAttribute('aria-current');});
    (state.tab === 'clusters' ? $('group-detail-slot') : $('atlas-detail-slot')).append($('journal-detail'));
    const u = new URL(location.href);
    if (state.tab === 'atlas') u.searchParams.delete('tab'); else u.searchParams.set('tab',state.tab);
    history.replaceState(null,'',u);
    if (state.tab === 'clusters') groups(); else if (state.tab === 'compare') comparison(); else atlas();
}
function addPeer(id) {
    if (!state.peers.includes(id)) {
        if (state.peers.length === 5) { $('message').textContent = '一次最多比较五本期刊。'; return; }
        state.peers.push(id);
    }
    $('message').textContent = ''; showTab('compare');
}
function events() {
    document.addEventListener('click',e=>{
        const b=e.target.closest('button');
        if (!b) return;
        const d=b.dataset;
        if (d.tab) showTab(d.tab);
        if (d.sort) {state.sort=d.sort; atlas();}
        if (d.tag) {if (state.tags.has(d.tag)) state.tags.delete(d.tag); else state.tags.add(d.tag); atlas();}
        if (d.id) {state.selected=d.id; atlas();}
        if (d.mode) {state.mode=d.mode; state.group=state.member=null; groups();}
        if (d.group) {state.group=state.group===d.group?null:d.group; state.member=null; groups();}
        if (d.member) {state.member=d.member; groups();}
        if (d.peer) addPeer(d.peer);
        if (d.remove) {state.peers=state.peers.filter(id=>id!==d.remove); comparison();}
    });
    ['query','jif-min','jif-max'].forEach(id=>on(id,'input',atlas));
    ['topic','tag-mode','subject','quartile','include-unknown'].forEach(id=>on(id,'change',atlas));
    ['year','compare-year'].forEach(id=>on(id,'change',()=>{changeYear(Number($(id).value)); atlas(); comparison();}));
    on('clear','click',()=>{state.tags.clear(); $('query').value=$('topic').value=''; $('tag-mode').value='any'; changeYear(yearList[0] || 0); atlas();});
    on('add-peer','click',()=>addPeer($('compare-add').value));
}
async function readJSON(path) {
    const r=await fetch(path,{cache:'no-cache'});
    if (!r.ok) throw Error('无法加载目录文件（HTTP '+r.status+'）');
    return r.json();
}
async function start() {
    const release=await readJSON('./release.json');
    catalog=await readJSON('./data/catalog.json?v='+encodeURIComponent(release.files['data/catalog.json']));
    byId=new Map(catalog.journals.map(j=>[j.id,j]));
    const names=[...catalog.journals].sort(compareNames);
    yearList=[...new Set(catalog.journals.flatMap(j=>[...j.metrics,...j.ranks].map(m=>m.year)))].sort((a,b)=>b-a);
    options('year',yearList); options('compare-year',yearList); changeYear(yearList[0] || 0);
    $('metric-filters').hidden=$('compare-year-wrap').hidden=!yearList.length;
    options('topic',[...new Set(names.flatMap(j=>j.topics))].sort(pinyinOrder.compare),'全部领域与主题');
    $('topic').closest('label').hidden = $('topic').options.length === 1;
    $('compare-add').innerHTML=names.map(j=>opt(j.id,displayName(j))).join('');
    $('tag-buttons').innerHTML=Object.entries(catalog.tags).filter(([k])=>names.some(j=>k in j.tags)).map(([k,v])=>'<button class="chip" data-tag="'+esc(k)+'">'+esc(v)+'</button>').join('');
    $('summary').textContent=names.length+' 本期刊　/　'+catalog.groups.length+' 个贡献取向　/　'+catalog.publishers.length+' 个出版集团或机构';
    $('stamp').textContent='Zotero 存档统计日期　'+(catalog.statistics_date || '未提供');
    $('published').textContent=release.published_at?'发布于 '+new Date(release.published_at).toLocaleDateString('zh-CN'):'公开目录预览';
    document.documentElement.dataset.release=release.release;
    events(); atlas(); showTab(new URL(location.href).searchParams.get('tab'));
}
start().catch(e=>{$('message').textContent=e.message;});
