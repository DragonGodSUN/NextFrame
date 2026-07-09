export interface WritingSetupCharacter {
  name: string;
  role: string;
  description: string;
}

export interface WritingSetupForm {
  title: string;
  genre: string;
  style: string;
  worldbuilding: string;
  characters: WritingSetupCharacter[];
  taboos: string;
  extra: string;
}

const EMPTY_CHARACTER: WritingSetupCharacter = {
  name: '',
  role: '',
  description: '',
};

const SECTION_ALIASES = {
  genre: ['作品类型', '类型', '题材', 'Genre', 'Work Type'],
  style: ['文风', '叙事风格', '语言风格', 'Style', 'Voice'],
  worldbuilding: ['世界观', '世界设定', '背景设定', 'Worldbuilding', 'World'],
  characters: ['角色卡', '角色', '人物', 'Characters', 'Character Cards'],
  taboos: ['禁忌情节', '禁忌', '避雷', '不要写', 'Taboos', 'Forbidden'],
  extra: ['其他补充', '其他要求', '补充', '备注', 'Extra', 'Other Notes', 'Notes'],
};

export function emptyWritingSetup(): WritingSetupForm {
  return {
    title: '',
    genre: '',
    style: '',
    worldbuilding: '',
    characters: [],
    taboos: '',
    extra: '',
  };
}

export function emptyWritingSetupCharacter(): WritingSetupCharacter {
  return { ...EMPTY_CHARACTER };
}

export function hasWritingSetupContent(form: WritingSetupForm): boolean {
  return Boolean(
    form.title.trim() ||
    form.genre.trim() ||
    form.style.trim() ||
    form.worldbuilding.trim() ||
    form.taboos.trim() ||
    form.extra.trim() ||
    form.characters.some((c) => c.name.trim() || c.role.trim() || c.description.trim()),
  );
}

export function parseWritingSetup(
  raw = '',
  meta: Record<string, unknown> = {},
  body?: string,
): WritingSetupForm {
  const source = body ?? stripFrontMatter(raw);
  const form: WritingSetupForm = {
    title: scalarMeta(meta, ['title', 'name']),
    genre: scalarMeta(meta, ['genre', 'type', 'work_type', 'workType']) || extractSection(source, SECTION_ALIASES.genre),
    style: scalarMeta(meta, ['style', 'voice']) || extractSection(source, SECTION_ALIASES.style),
    worldbuilding: scalarMeta(meta, ['worldbuilding', 'worldview', 'world']) || extractSection(source, SECTION_ALIASES.worldbuilding),
    characters: parseCharacters(extractSection(source, SECTION_ALIASES.characters)),
    taboos: extractSection(source, SECTION_ALIASES.taboos),
    extra: extractSection(source, SECTION_ALIASES.extra),
  };

  if (!hasWritingSetupContent(form) && source.trim()) {
    return { ...form, extra: source.trim() };
  }
  return form;
}

export function serializeWritingSetup(form: WritingSetupForm): string {
  const normalized = normalizeWritingSetup(form);
  if (!hasWritingSetupContent(normalized)) return '';

  const lines = [
    '---',
    `title: ${yamlString(normalized.title)}`,
    `genre: ${yamlString(normalized.genre)}`,
    '---',
    '',
  ];

  pushSection(lines, '作品类型', normalized.genre);
  pushSection(lines, '文风', normalized.style);
  pushSection(lines, '世界观', normalized.worldbuilding);

  const characters = normalized.characters.filter(
    (c) => c.name || c.role || c.description,
  );
  if (characters.length > 0) {
    lines.push('# 角色卡', '');
    for (const character of characters) {
      lines.push(`## ${character.name || '未命名角色'}`);
      if (character.role) lines.push(`- 身份/关系：${character.role}`);
      if (character.description) lines.push(`- 设定：${character.description}`);
      lines.push('');
    }
  }

  pushSection(lines, '禁忌情节', normalized.taboos);
  pushSection(lines, '其他补充', normalized.extra);

  return lines.join('\n').trimEnd() + '\n';
}

function normalizeWritingSetup(form: WritingSetupForm): WritingSetupForm {
  return {
    title: form.title.trim(),
    genre: form.genre.trim(),
    style: form.style.trim(),
    worldbuilding: form.worldbuilding.trim(),
    characters: form.characters.map((c) => ({
      name: c.name.trim(),
      role: c.role.trim(),
      description: c.description.trim(),
    })),
    taboos: form.taboos.trim(),
    extra: form.extra.trim(),
  };
}

function stripFrontMatter(raw: string): string {
  return raw.replace(/^---\s*\n[\s\S]*?\n---\s*\n?/, '');
}

function scalarMeta(meta: Record<string, unknown>, keys: string[]): string {
  for (const key of keys) {
    const value = meta[key];
    if (typeof value === 'string') return value;
  }
  return '';
}

function extractSection(body: string, aliases: string[]): string {
  for (const alias of aliases) {
    const pattern = new RegExp(`^(#{1,3})\\s*${escapeRegExp(alias)}\\s*$`, 'im');
    const match = pattern.exec(body);
    if (!match) continue;
    const level = match[1].length;
    const start = match.index + match[0].length;
    const rest = body.slice(start);
    const next = rest.search(new RegExp(`^#{1,${level}}\\s+\\S.*$`, 'm'));
    return (next >= 0 ? rest.slice(0, next) : rest).trim();
  }
  return '';
}

function parseCharacters(section: string): WritingSetupCharacter[] {
  if (!section.trim()) return [];
  const blocks = section.split(/^##\s+/m).map((part) => part.trim()).filter(Boolean);
  if (blocks.length === 0) return [{ ...EMPTY_CHARACTER, description: section.trim() }];

  return blocks.map((block) => {
    const [heading = '', ...rest] = block.split('\n');
    const detail = rest.join('\n').trim();
    return {
      name: heading.trim(),
      role: extractListValue(detail, ['身份/关系', '身份', '关系', 'Role']),
      description: extractListValue(detail, ['设定', '描述', '背景', 'Description']) || stripKnownListItems(detail),
    };
  });
}

function extractListValue(text: string, labels: string[]): string {
  for (const label of labels) {
    const pattern = new RegExp(`^-\\s*${escapeRegExp(label)}\\s*[：:]\\s*(.*)$`, 'im');
    const match = pattern.exec(text);
    if (match) return match[1].trim();
  }
  return '';
}

function stripKnownListItems(text: string): string {
  return text
    .split('\n')
    .filter((line) => !/^\s*-\s*(身份\/关系|身份|关系|Role|设定|描述|背景|Description)\s*[：:]/i.test(line))
    .join('\n')
    .trim();
}

function pushSection(lines: string[], title: string, value: string) {
  if (!value.trim()) return;
  lines.push(`# ${title}`, value.trim(), '');
}

function yamlString(value: string): string {
  return JSON.stringify(value.trim());
}

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}
