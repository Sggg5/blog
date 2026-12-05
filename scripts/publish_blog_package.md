# 博客稿件包发布（试用）
 
这一步不生成稿件，不调用付费 API，也不接管现有定时任务。用现有的 Codex 或 ChatGPT 先完成正文、封面和工程图，把同一次稿件的文件保存在仓库之外。测试包或未审定稿件不要推送到正式仓库。
 
```text
<package>/
  src/content/blog/<slug>.md
  public/images/blog/<slug>/cover.webp
  public/images/blog/<slug>/diagram.svg
```
 
Markdown 的封面和工程图路径写为 `/images/blog/<slug>/...`。一篇稿件只允许一张 WebP 封面和 1–3 张 SVG。使用 Python 3.10+、Git 和符合仓库要求的 Node/npm；真实发布时需要已获授权的 Git 写入身份。请从本仓库跟踪该脚本的分支运行：
 
```sh
python scripts/publish_blog_package.py "<package>"
python scripts/publish_blog_package.py "<package>" --publish
```
 
- 第一条先核对稿件包并运行仓库原有两个检查脚本和 Astro 构建。校验在临时 Git 工作树进行，不改当前工作目录，也不推送。
- 第二条只有在全部预检通过后，才把正文和图片放进同一个提交，以普通快进推送提交至 `origin/main`，不强推、不删除、不覆盖既有稿件。运行前检查 `origin` 指向预期仓库。若相同稿件已在远端，命令只输出原文章 SHA，不重复提交。
- `pushed_check_production` 与 `already_present_check_production` 都不是“上线成功”。保留末行 JSON 的 SHA，查看对应 GitHub 检查及现有 Verify Blog Production Release 工作流；核对 R2、Astro、Cloudflare Pages 和 `WEBSITE_RELEASE_SUCCESS`，再从正式首页打开新文确认 HTTP 200 和标题。检查尚未完成时，用原 SHA 复验，不重新发布。
- 若工具中断、预检报错或推送结果不明，保留原稿件包和日志。修正输入或确认远端状态后，用同一包再跑；发现路径冲突时不覆盖。测试通过不表示 Windows 定时器或线上自动化已经接通。
