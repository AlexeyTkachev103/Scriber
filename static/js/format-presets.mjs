export const FORMAT_EXAMPLES = [
  {id:'book', name:'Book page', description:'Serif text in one comfortable column.',
    page:{columns:1, margins:'normal'}, base_size:11.5,
    styles:{body:{font_category:'serif', line_spacing:'1.15'}, title:{font_category:'serif'}, subtitle:{font_category:'serif'}}},
  {id:'article', name:'Two-column article', description:'Two columns with a wide gap.',
    page:{columns:2, margins:'narrow', column_gap:'large'}, base_size:11,
    styles:{body:{align:'justify'}, title:{align:'left'}}},
  {id:'notes', name:'Wide-margin notes', description:'Extra room around larger, spaced text.',
    page:{columns:1, margins:'wide'}, base_size:13,
    styles:{body:{line_spacing:'1.5', space_after:'medium'}, title:{align:'left'}, subtitle:{space_before:'large'}}},
];

export function examplePreset(defaults, id) {
  const example = FORMAT_EXAMPLES.find(item => item.id === id);
  if (!example) return null;
  const preset = structuredClone(defaults);
  Object.assign(preset.page, example.page);
  for (const [kind, changes] of Object.entries(example.styles)) Object.assign(preset.styles[kind], changes);
  preset.base_size = example.base_size;
  preset.source = example.name;
  return preset;
}
