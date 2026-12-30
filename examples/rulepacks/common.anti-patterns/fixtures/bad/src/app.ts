// 故意违规：硬编码密钥 + 调试输出 + 无主待办（且缺少 docs/PRD.md）
export const API_KEY = "sk-1234567890abcdefABCDEF";

export function boot(): void {
  console.log(API_KEY);
  // TODO 清理调试代码
}
