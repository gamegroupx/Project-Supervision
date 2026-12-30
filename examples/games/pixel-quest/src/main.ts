// Pixel Quest 演示项目：故意包含多处违规，用于端到端「被拦 → 修复 → 通过」演示
declare function loadAsset(key: string): void;

export function boot(): void {
  loadAsset("item_sword");
  loadAsset("item_shield"); // ← 缺素材：art.refs.exist (block)
  console.log("pixel quest booted"); // ← 调试输出：common.no_debug_leftover (block)
  // TODO: 加入音效（未标注负责人 → common.todo_owner warn）
}
