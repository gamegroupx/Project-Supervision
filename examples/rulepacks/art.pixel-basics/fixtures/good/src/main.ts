// 合法：命名的素材引用存在，且 ui_icon_ 前缀文件名被命名规则的 exclude 放行
declare function loadAsset(key: string): void;

loadAsset("item_sword");
