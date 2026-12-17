# YK.txt JS 自动维护

## 日常使用
1. 把新的 .js 文件上传到仓库的 js/ 目录（可放子目录）。
2. 推送后 GitHub Actions 自动运行。
3. 未绑定的 JS 会作为新站点追加到 YK.txt；同一文件不会重复添加。
4. 要替换旧站点，编辑 manifest.json 中对应站点的 js_file，填写相对路径，例如 新版.js 或 vendor/新版.js。
5. 未明确绑定时绝不自动替换旧源；映射文件缺失时保留旧配置。

## 固定订阅地址
https://raw.githubusercontent.com/edc8/gieek/main/YK.txt

## 说明
- JS 文件不会被解析、改写或执行，api 直接指向 GitHub Raw 文件。
- 修改 YK.txt 前会备份到 backup/。
- 保留 wallpaper、logo、warningText、spider、parses、flags 和原站点其他字段。
- 上传 JS 或修改映射时自动运行；另每 6 小时定时运行。
