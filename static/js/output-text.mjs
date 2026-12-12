// Output filtering never modifies the editable transcript.
import {hideMeta, withoutMeta} from './meta-notes.mjs';
import {$} from './ui.mjs';

export const outputPage = page => $('#no-meta').checked ? withoutMeta(page) : page;

export const outputText = text => $('#no-meta').checked ? hideMeta(text) : text;
