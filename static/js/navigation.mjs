// Settings history, focus, and workspace navigation.

import {activity} from './activity.mjs';
import {ocrSetupIssue} from './settings.mjs';
import {$, $$, confirmAction, jumpTo, status} from './ui.mjs';
import {clearWorkspace} from './workspace-view.mjs';
import {workspaceState} from './workspace.mjs';

export let settingsOpen = false;

let openedSettingsHere = false;

let returnFocus = null;

let returnScroll = 0;

let returnTarget = '';

const SETTINGS_HASH = '#settings';

function focusWelcome() {
  window.scrollTo(0, 0);
  $('#welcome-title').focus({preventScroll:true});
}

export function syncView() {
  const next = location.hash === SETTINGS_HASH;
  if (next === settingsOpen) return;
  if (next) {
    returnFocus = document.activeElement;
    returnScroll = window.scrollY;
    // Navigating the browser history must not leave a modal from the other view open.
    for (const dialog of $$('dialog[open]')) dialog.close('cancel');
  } else if ($('#confirm').open) { $('#confirm').close('cancel'); }
  settingsOpen = next;
  $('#drop').hidden = $('#open-settings').hidden = settingsOpen;
  $('#settings').hidden = !settingsOpen;
  if (settingsOpen) {
    window.scrollTo(0, 0); $('#settings-title').focus({preventScroll:true});
  } else if (returnTarget) {
    if (returnTarget === 'welcome-title') focusWelcome();
    else jumpTo(returnTarget);
    returnTarget = '';
  } else {
    window.scrollTo(0, returnScroll);
    const target = returnFocus?.getClientRects().length && returnFocus !== document.body && !returnFocus.disabled
      ? returnFocus : $('#open-settings');
    target.focus({preventScroll:true});
  }
}

export function openSettings() {
  if (settingsOpen || activity.busy || activity.loadingExample) return;
  history.pushState({scriberSettings: true}, '', SETTINGS_HASH);
  openedSettingsHere = true; syncView();
}

function backToPages(target = '') {
  returnTarget = target;
  if (openedSettingsHere && history.state?.scriberSettings) history.back();
  else {
    history.replaceState(null, '', location.pathname + location.search);
    syncView();
  }
}

export function bindNavigation() {
  $('#choose-scan-engine').onclick = () => {
    const {target} = ocrSetupIssue() ?? {};
    if (!target) return;
    if (target === 'scan-languages-title') jumpTo(target);
    else { openSettings(); if (settingsOpen) jumpTo(target); }
  };
  $('#go-home').onclick = async () => {
    if ($('#go-home').disabled || $('#confirm').open) return;
    if (workspaceState.pages.length) {
      if (!await confirmAction('Start over?', 'This removes pages, transcripts, and translations in this tab. Saved settings and recent files will stay.', 'Start over')) return;
      if ($('#go-home').disabled) return;
      clearWorkspace();
    } else status('');
    if (settingsOpen) backToPages('welcome-title');
    else focusWelcome();
  };
  history.scrollRestoration = 'manual';
  window.addEventListener('popstate', syncView);
  window.addEventListener('hashchange', syncView);
  $('#open-settings').onclick = openSettings;
  $('#open-translation-settings').onclick = () => { openSettings(); if (settingsOpen) jumpTo('translation-settings-title'); };
  $('#back-settings').onclick = () => backToPages();
  $('#edit-languages').onclick = () => backToPages('scan-languages-title');
  $('#view-scan').onclick = () => jumpTo('scan-title');
  $('#view-output').onclick = () => jumpTo('document-title');
}
