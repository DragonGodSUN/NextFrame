import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, fireEvent } from '@testing-library/react';
import '../i18n';
import { NoRegretModal } from './NoRegretModal';

describe('NoRegretModal', () => {
  const base = { onConfirm: vi.fn(), onCancel: vi.fn() };
  beforeEach(() => { vi.clearAllMocks(); });

  it('renders nothing when closed', () => {
    const { container } = render(<NoRegretModal open={false} {...base} />);
    expect(container.querySelector('.nf-modal-overlay')).toBeNull();
  });

  it('renders title and body when open', () => {
    const { getByText } = render(<NoRegretModal open {...base} />);
    expect(getByText('关闭落子无悔？')).toBeTruthy();
    expect(getByText('关闭后即可重新删除正文。反复删改是文章难产的元凶——真的要悔这步棋吗？')).toBeTruthy();
  });

  it('shows a rotated admonition line under the body', () => {
    const { container } = render(<NoRegretModal open {...base} />);
    const descs = container.querySelectorAll('.nf-setting-desc');
    expect(descs.length).toBe(2); // fixed body + admonition
    expect((descs[1].textContent || '').length).toBeGreaterThan(0);
    expect((descs[1].textContent || '')).not.toBe(descs[0].textContent);
  });

  it('calls onConfirm from the confirm button only', () => {
    const { getByText } = render(<NoRegretModal open {...base} />);
    fireEvent.click(getByText('确认关闭'));
    expect(base.onConfirm).toHaveBeenCalledTimes(1);
    expect(base.onCancel).not.toHaveBeenCalled();
  });

  it('calls onCancel from cancel button and overlay click', () => {
    const { getByText, container } = render(<NoRegretModal open {...base} />);
    fireEvent.click(getByText('取消'));
    expect(base.onCancel).toHaveBeenCalledTimes(1);
    fireEvent.click(container.querySelector('.nf-modal-overlay')!);
    expect(base.onCancel).toHaveBeenCalledTimes(2);
    expect(base.onConfirm).not.toHaveBeenCalled();
  });
});
