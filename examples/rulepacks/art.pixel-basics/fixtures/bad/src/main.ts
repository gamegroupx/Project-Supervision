// 故意违规：引用了不存在的素材 key
declare function loadAsset(key: string): void;

loadAsset("item_missing");
