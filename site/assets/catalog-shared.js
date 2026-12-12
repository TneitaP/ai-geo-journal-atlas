'use strict';
const $ = id => document.getElementById(id);

// Both pages load this file in <head> so the first paint uses the selected palette.
function initTheme() {
    const key = 'ai-geo-journal-atlas.theme';
    const system = window.matchMedia('(prefers-color-scheme: dark)');
    const root = document.documentElement;
    let preference;
    try {
        preference = localStorage.getItem(key);
    } catch (error) {
        if (error.name !== 'SecurityError') throw error;
    }

    function apply() {
        const dark = preference ? preference === 'dark' : system.matches;
        root.dataset.theme = dark ? 'dark' : 'light';
        const toggle = $('theme-toggle');
        if (!toggle) return;
        toggle.setAttribute('aria-pressed', String(dark));
        toggle.title = dark ? '切换到浅色模式' : '切换到深色模式';
        document.querySelector('meta[name="theme-color"]').content = getComputedStyle(root).getPropertyValue('--mast').trim();
    }

    apply();
    document.addEventListener('DOMContentLoaded', () => {
        apply();
        system.addEventListener('change', apply);
        $('theme-toggle').addEventListener('click', () => {
            preference = root.dataset.theme === 'light' ? 'dark' : 'light';
            apply();
            try {
                localStorage.setItem(key, preference);
            } catch (error) {
                // With storage blocked or full, the switch still works for the current page.
                if (!['SecurityError', 'QuotaExceededError'].includes(error.name)) throw error;
            }
        });
    });
}
initTheme();

const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const opt = (value, label) => '<option value="' + esc(value) + '">' + esc(label) + '</option>';
const el = (v, fallback = '—') => v == null || v === '' ? fallback : esc(v);
const best = '最佳分区';
function metrics(j, year, subject) {
    const metric = j.metrics.find(m => m.year === +year), rank = j.ranks.find(r => r.year === +year && r.subject === subject);
    return { jif: metric?.jif ?? null, q: rank?.quartile ?? null, source: metric?.source || '' };
}
const englishOrder = new Intl.Collator('en', { sensitivity: 'base', numeric: true });
const pinyinOrder = new Intl.Collator('zh-Hans-CN-u-co-pinyin', { sensitivity: 'base', numeric: true });
const displayName = j => j.title_en || j.title_zh || j.title;
function compareNames(a, b) {
    if (Boolean(a.title_en) !== Boolean(b.title_en)) return a.title_en ? -1 : 1;
    const collator = a.title_en ? englishOrder : pinyinOrder;
    return collator.compare(displayName(a), displayName(b)) || pinyinOrder.compare(a.title_zh, b.title_zh) || englishOrder.compare(a.id, b.id);
}
function timeCell(j, key) {
    const v = j.times[key];
    if (!v) return '<small class="subtle">' + (j.inactive ? '不适用' : '待核实') + '</small>';
    const label = v.kind === 'sample' ? '样本估算 · n=' + v.n : '官网';
    return '<b class="day-value">' + el(v.days) + '</b><small class="cell-note">' +
        esc(label + ' · ' + v.statistic) + '</small><small class="cell-note">' + esc(v.period) + '</small>';
}
const sourceLink = (href, label) => /^https?:\/\//i.test(href || '') ?
    '<a href="' + esc(href) + '" target="_blank" rel="noreferrer">' + esc(label) + ' ↗</a>' : '';
function sortJournals(list, sort, year) {
    if (sort === 'name') return list.sort(compareNames);
    const value = sort === 'archive' ? j => j.article_count : j => j.metrics.find(m => m.year === year)?.jif ?? null;
    return list.sort((a, b) => {
        const left = value(a), right = value(b);
        if ((left === null) !== (right === null)) return left === null ? 1 : -1;
        return left === right ? compareNames(a, b) : right - left;
    });
}
