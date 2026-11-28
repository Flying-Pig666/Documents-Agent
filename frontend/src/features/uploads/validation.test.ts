import { describe, expect, it } from 'vitest';

import {
  MAX_BYTES_GENERAL,
  MAX_BYTES_TEXT,
  formatBytes,
  suffixOf,
  validateLocalFile,
} from './validation';

function makeFile(name: string, size: number): File {
  return new File(['x'.repeat(size)], name, { type: 'text/plain' });
}

describe('validateLocalFile', () => {
  it('accepts supported formats within the size limit', () => {
    const cases: Array<[string, string]> = [
      ['report.docx', 'docx'],
      ['sheet.xlsx', 'xlsx'],
      ['slides.pptx', 'pptx'],
      ['doc.pdf', 'pdf'],
      ['data.csv', 'csv'],
      ['notes.md', 'md'],
      ['note.txt', 'txt'],
      ['photo.png', 'png'],
      ['photo.jpg', 'jpeg'],
      ['photo.jpeg', 'jpeg'],
      ['image.webp', 'webp'],
    ];

    for (const [name, format] of cases) {
      const result = validateLocalFile(makeFile(name, 1024));
      expect(result.accepted).toBe(true);
      expect(result.format).toBe(format);
      expect(result.reason).toBeNull();
    }
  });

  it('rejects unsupported and legacy/macro formats', () => {
    const rejected = ['legacy.doc', 'book.xls', 'deck.ppt', 'macro.docm', 'sheet.xlsm', 'deck.pptm', 'archive.zip'];
    for (const name of rejected) {
      const result = validateLocalFile(makeFile(name, 1024));
      expect(result.accepted).toBe(false);
      expect(result.reason).not.toBeNull();
    }
  });

  it('enforces the 2 MB text limit and 50 MB general limit', () => {
    const tooLargeText = validateLocalFile(makeFile('notes.md', MAX_BYTES_TEXT + 1));
    expect(tooLargeText.accepted).toBe(false);
    expect(tooLargeText.reason).toContain('2 MB');

    const tooLargeGeneral = validateLocalFile(makeFile('doc.pdf', MAX_BYTES_GENERAL + 1));
    expect(tooLargeGeneral.accepted).toBe(false);
    expect(tooLargeGeneral.reason).toContain('50 MB');

    const textAtLimit = validateLocalFile(makeFile('note.txt', MAX_BYTES_TEXT));
    expect(textAtLimit.accepted).toBe(true);
  });
});

describe('formatBytes / suffixOf', () => {
  it('formats byte sizes compactly', () => {
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(2048)).toBe('2.0 KB');
    expect(formatBytes(1024 * 1024 * 3)).toBe('3.0 MB');
  });

  it('lowercases and extracts the suffix', () => {
    expect(suffixOf('Report.PDF')).toBe('.pdf');
    expect(suffixOf('noext')).toBe('');
  });
});
