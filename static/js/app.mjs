// Wire up the browser workspace and load server options.

import {activity} from './activity.mjs';
import {loadOptions} from './api.mjs';
import {paintControls} from './controls.mjs';
import {bindFormat, initFormat, paintFormat} from './format.mjs';
import {addFiles, bindImports} from './imports.mjs';
import {bindNavigation, syncView} from './navigation.mjs';
import {bindJobs} from './ocr-jobs.mjs';
import {bindOutput} from './output.mjs';
import {bindRecentFiles} from './recent.mjs';
import {bindRedraw} from './redraw.mjs';
import {bindSettings, initOcrSettings} from './settings.mjs';
import {bindTranslation, initTranslationSettings} from './translation.mjs';
import {$, $$, info} from './ui.mjs';
import {bindWorkspace, paintDocuments, paintList, paintPage} from './workspace-view.mjs';
import {completed, workspaceState} from './workspace.mjs';

function paint() { paintDocuments(); paintList(); paintPage(); paintControls(); }

$('#show-job-details').onclick = () => $('#job-details').showModal();

$('#clear-log').onclick = () => {
  $('#log').replaceChildren(); $('#job-details').close(); $('#show-job-details').hidden = true;
  $('#open-settings').focus();
};

for (const button of $$('[data-close]')) button.onclick = () => button.closest('dialog').close();

window.addEventListener('beforeunload', event => { if (completed(workspaceState.pages).length || activity.busy) { event.preventDefault(); event.returnValue = ''; } });

bindRedraw(paint, paintControls);
bindWorkspace();
bindRecentFiles(addFiles);
bindImports();
bindJobs();
bindTranslation();
bindOutput();
bindFormat();
bindSettings();
bindNavigation();

$('#engine').value = '';

paint();
syncView();

loadOptions().then(() => {
  initFormat();
  initTranslationSettings();
  paintFormat();
  initOcrSettings();
}).catch(error => info($('#settings-load-status'), `Could not load OCR settings: ${error.message} Reload Scriber to try again.`, true));
