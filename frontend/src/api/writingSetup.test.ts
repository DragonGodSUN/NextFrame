import { describe, expect, it } from 'vitest';
import {
  emptyWritingSetup,
  hasWritingSetupContent,
  parseWritingSetup,
  serializeWritingSetup,
  type WritingSetupForm,
} from './writingSetup';

describe('writingSetup', () => {
  it('serializes empty setup to an empty raw document', () => {
    const form = emptyWritingSetup();
    expect(hasWritingSetupContent(form)).toBe(false);
    expect(serializeWritingSetup(form)).toBe('');
  });

  it('puts title and genre into front matter', () => {
    const raw = serializeWritingSetup({
      ...emptyWritingSetup(),
      title: '雾港',
      genre: '悬疑',
    });
    expect(raw).toContain('title: "雾港"');
    expect(raw).toContain('genre: "悬疑"');
    expect(raw).toContain('# 作品类型\n悬疑');
  });

  it('serializes style worldbuilding taboos and extra into body sections', () => {
    const raw = serializeWritingSetup({
      ...emptyWritingSetup(),
      style: '冷峻克制',
      worldbuilding: '近未来海港城市',
      taboos: '不要写失忆',
      extra: '保持第三人称',
    });
    expect(raw).toContain('# 文风\n冷峻克制');
    expect(raw).toContain('# 世界观\n近未来海港城市');
    expect(raw).toContain('# 禁忌情节\n不要写失忆');
    expect(raw).toContain('# 其他补充\n保持第三人称');
  });

  it('serializes character cards with h2 headings', () => {
    const raw = serializeWritingSetup({
      ...emptyWritingSetup(),
      characters: [
        { name: '林晚', role: '调查员', description: '谨慎，怕水，寻找失踪妹妹' },
      ],
    });
    expect(raw).toContain('# 角色卡');
    expect(raw).toContain('## 林晚');
    expect(raw).toContain('- 身份/关系：调查员');
    expect(raw).toContain('- 设定：谨慎，怕水，寻找失踪妹妹');
  });

  it('round-trips parsed structured content', () => {
    const form: WritingSetupForm = {
      title: '星桥',
      genre: '科幻',
      style: '简洁',
      worldbuilding: '轨道城邦',
      characters: [
        { name: '祁安', role: '工程师', description: '不信任 AI' },
      ],
      taboos: '不要写成救世主',
      extra: '章节结尾保留悬念',
    };
    const parsed = parseWritingSetup(serializeWritingSetup(form), {
      title: form.title,
      genre: form.genre,
    });
    expect(parsed).toEqual(form);
  });

  it('keeps unrecognized legacy raw content in extra', () => {
    const parsed = parseWritingSetup('', {}, '这是一段旧版自由设定，没有标题。');
    expect(parsed.extra).toBe('这是一段旧版自由设定，没有标题。');
  });

  it('tolerates missing body sections', () => {
    const parsed = parseWritingSetup('', { title: '空城' }, '# 文风\n安静');
    expect(parsed.title).toBe('空城');
    expect(parsed.style).toBe('安静');
    expect(parsed.characters).toEqual([]);
    expect(parsed.taboos).toBe('');
  });
});
