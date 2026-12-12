// Opt-in recent files and reopening originals.

import {activity} from './activity.mjs';
import {isPdf} from './pdf-import.mjs';
import {clearRecentFiles, listRecentFiles, reopenRecentFile, setRememberRecent} from './recent-files.mjs';
import {$, $$, element, info} from './ui.mjs';
import {workspaceState} from './workspace.mjs';

let addFiles;

export let recentState = {remember:false, files:[]};

let recentPending = true;

let recentUnavailable = false;

let recentRevision = 0;

export function paintRecentControls() {
  const disabled = recentPending || recentUnavailable || activity.addingFiles || activity.loadingExample || !!activity.busy;
  if (!recentPending) $('#remember-recent').checked = recentState.remember;
  $('#remember-recent').disabled = $('#clear-recent').disabled = disabled;
  for (const button of $$('#recent-list button')) button.disabled = disabled;
}

function paintRecentFiles() {
  const list = $('#recent-list'), hasFiles = recentState.remember && recentState.files.length > 0;
  list.hidden = $('#clear-recent').hidden = !hasFiles;
  $('#recent-empty').hidden = !recentState.remember || hasFiles;
  list.replaceChildren(...(hasFiles ? recentState.files.map(item => {
    const row = element('li'), open = element('button', undefined, 'quiet recent-open');
    const kind = isPdf(item) ? 'PDF' : 'Image';
    const size = item.size >= 1024 ** 2 ? `${(item.size / 1024 ** 2).toFixed(1)} MB` : `${Math.max(1, Math.round(item.size / 1024))} KB`;
    open.type = 'button'; open.setAttribute('aria-label', `Reopen ${item.name}`);
    open.append(element('span', item.name, 'recent-name'), element('small', `${kind} · ${size}`));
    open.onclick = () => addFiles([reopenRecentFile(item)]);
    const remove = element('button', 'Remove', 'text-button');
    remove.type = 'button'; remove.setAttribute('aria-label', `Remove ${item.name} from recent files`);
    remove.onclick = async () => {
      await updateRecents(() => clearRecentFiles(item.key), 'File removed from recent files.');
      ($('#recent-list button') || $('#remember-recent')).focus();
    };
    row.append(open, remove);
    return row;
  }) : []));
  paintRecentControls();
}

export async function updateRecents(action, message = '', reading = false) {
  const version = ++recentRevision;
  recentPending = true; paintRecentControls();
  try {
    const state = await action();
    if (version !== recentRevision) return;
    recentState = state;
    recentUnavailable = false;
    info($('#recent-status'), message);
  } catch (error) {
    if (version !== recentRevision) return;
    if (reading) recentUnavailable = true;
    info($('#recent-status'), error.name === 'QuotaExceededError' ? 'Not enough browser storage to remember these files.' :
      'Recent files could not be updated in this browser.', true);
  } finally {
    if (version === recentRevision) { recentPending = false; paintRecentFiles(); }
  }
}

export function bindRecentFiles(openFiles) {
  addFiles = openFiles;
  $('#remember-recent').onchange = event => {
    const enabled = event.target.checked;
    updateRecents(() => setRememberRecent(enabled), enabled ? 'New files will be remembered in this browser.' : 'Recent files turned off and cleared.');
  };
  $('#clear-recent').onclick = async () => {
    await updateRecents(() => clearRecentFiles(), 'Recent files cleared.');
    $('#remember-recent').focus();
  };
  window.addEventListener('focus', () => {
    if (!recentPending && !workspaceState.pages.length && !activity.busy) updateRecents(listRecentFiles, '', true);
  });
  updateRecents(listRecentFiles, '', true);
}
