# JS 源文件目录

以后把新的 JavaScript 影视源文件（.js）上传到本目录，可放子目录。

- 文件名（不含 .js）与原站点 key 完全相同时，自动替换该站点 api。例如 dushi.js 对应 dushi，量子资源.js 对应量子资源。
- 文件名不匹配任何旧站点时，自动作为新站点追加到根目录 YK.txt。
- 若文件名与旧站点 key 不同，可在根目录 manifest.json 中填写对应 js_file。不会猜测替换对象。

上传后 GitHub Actions 自动运行。原有订阅地址不变。
