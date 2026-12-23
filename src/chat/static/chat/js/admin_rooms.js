const tabs   = document.querySelectorAll('.tab');
const rows   = document.querySelectorAll('tbody tr[data-status]');
const counts = { active: 0, deleted: 0 };

rows.forEach(r => { counts[r.dataset.status] = (counts[r.dataset.status] || 0) + 1; });
document.getElementById('count-active').textContent  = counts.active  || 0;
document.getElementById('count-deleted').textContent = counts.deleted || 0;

const VALID_TABS = ['active', 'deleted'];
const TAB_KEY = 'roomControlTab';

function switchTab(target) {
    tabs.forEach(t => t.classList.toggle('active', t.dataset.tab === target));
    rows.forEach(r => { r.hidden = r.dataset.status !== target; });
    document.getElementById('empty-active').hidden  = target !== 'active'  || counts.active  > 0;
    document.getElementById('empty-deleted').hidden = target !== 'deleted' || counts.deleted > 0;
    try { sessionStorage.setItem(TAB_KEY, target); } catch {}
}

tabs.forEach(t => t.addEventListener('click', () => switchTab(t.dataset.tab)));

// Restore the tab last used this session (so deleting/restoring a room keeps
// you on the same tab after the redirect), defaulting to active.
let initialTab = 'active';
try {
    const saved = sessionStorage.getItem(TAB_KEY);
    if (VALID_TABS.includes(saved)) initialTab = saved;
} catch {}
switchTab(initialTab);

let pendingForm = null;
function confirmDelete(btn) {
    pendingForm = btn.closest('form');
    document.getElementById('modal-roomname').textContent = btn.dataset.roomname;
    document.getElementById('delete-modal').classList.add('open');
}
function closeModal() {
    document.getElementById('delete-modal').classList.remove('open');
    pendingForm = null;
}
document.querySelectorAll('[data-roomname]').forEach(btn => btn.addEventListener('click', () => confirmDelete(btn)));
document.getElementById('modal-cancel').addEventListener('click', closeModal);
document.getElementById('modal-confirm').addEventListener('click', () => { if (pendingForm) pendingForm.submit(); });
document.getElementById('delete-modal').addEventListener('click', e => { if (e.target === e.currentTarget) closeModal(); });

document.querySelectorAll('.flash-notification').forEach(el => {
    setTimeout(() => {
        el.style.transition = 'opacity 0.8s ease';
        el.style.opacity = '0';
        setTimeout(() => el.remove(), 800);
    }, 6000);
});
