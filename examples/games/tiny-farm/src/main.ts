// Tiny Farm 演示项目：干净样例，挂载同样的规则包应全部通过
declare function loadAsset(key: string): void;

// TODO(me): 下批次加入天气系统
export function boot(): void {
  loadAsset("crop_carrot");
}
