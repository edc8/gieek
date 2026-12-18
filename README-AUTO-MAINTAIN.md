# YK.txt Python 采集源自动维护

## 上传方式
把新的 Python 采集源文件（.py）上传到仓库根目录的 py/ 文件夹，可放在子目录。上传后 GitHub Actions 自动执行，无需本机运行脚本。

## 自动规则
1. 已有 8 个 Python 站点建立映射：dushi、netflixgc、nfys、boju、zuiying、duoduo、jpyyz、dmh。
2. 映射文件名按原配置 API 的文件名设置：ds.py、netflixgc_spider.py、nfys.py、boju.py、zuiying.py、duoduo.py、jpyyz.py、dmh.py。
3. 上传映射文件后，自动把对应站点 api 改为本仓库 py/ 下的 Raw 地址，并统一添加 `https://v4.gh-proxy.org/` 加速前缀。
4. 其他未匹配的 .py 文件自动作为新 Python 站点追加到 YK.txt，api 地址同样自动添加 `https://v4.gh-proxy.org/` 前缀。
5. 若上传文件名与某个旧站点 key 完全相同，也会精确替换该站点。
6. 不执行或改写 Python 文件内容。
7. 自动维护会识别已加速地址，不重复添加前缀；旧的未加速仓库 Raw 地址在脚本重新维护时也会规范化为加速地址。

## 原订阅地址保持不变
https://raw.githubusercontent.com/edc8/gieek/main/YK.txt

修改 YK.txt 前会自动备份到 backup/。wallpaper、logo、warningText、spider、parses、flags 和其他原配置均保留。
