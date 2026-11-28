import type { FileRole, SupportedFormat, UploadRecord } from '../../lib/api/types';

const OFFICE_FORMATS: ReadonlySet<SupportedFormat> = new Set([
  'docx',
  'xlsx',
  'pptx',
]);

/**
 * Provisional roles derived only from upload facts. The Agent still makes the
 * final role decision after understanding the user's instruction.
 */
export function candidateRolesForUpload(record: UploadRecord): FileRole[] {
  const roles: FileRole[] = [];
  const add = (role: FileRole) => {
    if (!roles.includes(role)) roles.push(role);
  };

  if (OFFICE_FORMATS.has(record.format)) {
    if (record.preflight.template_candidate) add('template');
    add('source_file');
    if (record.format === 'xlsx') add('data_source');
    add('conversion_input');
    return roles;
  }

  if (record.format === 'csv') {
    add('data_source');
    add('conversion_input');
    return roles;
  }

  if (record.format === 'png' || record.format === 'jpeg' || record.format === 'webp') {
    add('reference_image');
    return roles;
  }

  add('source_file');
  if (record.format === 'pdf' || record.format === 'md' || record.format === 'txt') {
    add('conversion_input');
  }
  return roles;
}
