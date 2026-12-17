# YK.txt JS 自动维护

## 日常使用
1. 把新的 .js 文件上传到仓库的 js/ 目录（可放子目录）。
2. 推送后 GitHub Actions 自动运行。
3. 如果 JS 文件名（不含扩展名）与原站点 key 完全相同，会自动替换该站点的 api。例如 dushi.js 替换 dushi，量子资源.js 替换 量子资源。
4. 文件名没有匹配到旧站点时，会作为新站点追加到 YK.txt；同一 Raw URL 不会重复添加。
5. 如果新 JS 文件名与旧站点 key 不同，可在 manifest.json 对应站点的 js_file 中填写文件相对路径；未明确绑定时绝不猜测替换对象。
6. 映射文件缺失时保留旧配置，不自动删除站点。

## 固定订阅地址
https://raw.githubusercontent.com/edc8/gieek/main/YK.txt

## 说明
- JS 文件不会被解析、改写或执行，api 直接指向 GitHub Raw 文件。
- 修改 YK.txt 前会备份到 backup/。
- 保留 wallpaper、logo、warningText、spider、parses、flags 和原站点其他字段。
- 上传 JS 或修改维护脚本/映射时自动运行；另每 6 小时定时运行。
