# Joy-Y

Joy 的 AltStore / SideStore 静态软件源。

## 导入

在 AltStore / SideStore 的「源（Sources）」中添加以下地址：

```
https://raw.githubusercontent.com/Joy-y-y/joy-gallery/main/all-apps.json
```

## 说明

- 本源共收录 **41** 个应用，应用元数据、图标、截图与 IPA 下载链接均复用自公开开源项目（镜像自 [AltGallery](https://github.com/bebound/AltGallery)）。
- 图标、截图与 IPA 本体仍托管在原项目的 GitHub Releases / 仓库地址，本仓库只维护源清单 JSON。
- 如需替换为自有应用、图标、截图与 IPA 链接，修改 `all-apps.json` 中对应条目即可。

## 自动更新

- GitHub Actions 工作流 `Update apps to latest releases` 每 6 小时运行一次 `scripts/update_apps.py`，逐个检查每个应用上游仓库的最新 Release，自动把 `all-apps.json` 中的版本号、发布日期、文件大小、下载链接和更新说明换成最新版。
- 因此在 AltStore / SideStore 里刷新本源后下载到的就是最新版，无需手动改清单。
- 匹配不明确（例如上游同时发布多个 IPA 变体）或上游仓库失效的应用会被跳过并在工作流日志中报告，不会乱猜链接。

## 文件

- `all-apps.json` — AltStore 格式软件源清单
- `scripts/update_apps.py` — 自动更新脚本
- `.github/workflows/update-apps.yml` — 定时自动更新工作流
