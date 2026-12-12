// Active imports and recognition jobs.

export const activity = {
  busy: '',
  stop: false,
  batchJob: null,
  stopImports: false,
  addingFiles: false,
  loadingExample: false,
  pdfController: null,
  activeOcr: null,
  activeScan: null,
  activeTranslation: null,
};

export const newJob = () => ({controller:new AbortController(), jobId:'', cancelled:false});

export const batchPrefix = batch => batch ? `Document ${batch.index} of ${batch.size} · ` : '';
