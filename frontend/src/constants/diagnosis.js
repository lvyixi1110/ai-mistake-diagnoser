/** 与 docs/api-contract.md §2 保持一致，禁止在别处另起一套名称。 */
export const ERROR_TYPE_LABELS = {
  concept_confusion: '概念混淆',
  formula_misuse: '公式误用',
  logic_gap: '逻辑漏洞',
  calculation_slip: '计算笔误',
  misreading: '审题错误',
}

export const STEP_STATUS_LABELS = {
  ok: '正确',
  error: '出错',
  uncertain: '存疑',
}

export const DIFFICULTY_LABELS = {
  easy: '基础',
  medium: '中等',
  hard: '进阶',
}

export function errorTypeLabel(code) {
  if (!code) return '未判定'
  return ERROR_TYPE_LABELS[code] || code
}
