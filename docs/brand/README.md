<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="../readme/frost-zh-compact.webp">
    <img src="../readme/frost-zh.webp" width="100%" alt="ContextDock · 你忙的时候，也有人替你留心。">
  </picture>
</p>

## ContextDock · Frost

《差一点》里，六个方向的线索最终合成一枚雪花。小渡仍是你的个人助理。屏幕、手机通知和桌面图标使用同一条轮廓。字标由 Newsreader 字体转为矢量路径，无须安装字体。

The six arms of the Frost mark trace the outline in the short film. The personal agent is still called Dori. The Newsreader wordmark is outlined so the app works without an installed font.

| 用途 · Usage | 文件 · Artwork |
| --- | --- |
| 浅色背景 · Light surface | [组合标志 · Lockup](lockup.svg) · [图形 · Symbol](dori-transparent.svg) |
| 深色背景 · Dark surface | [组合标志 · Lockup](lockup-ivory.svg) · [图形 · Symbol](dori-white.svg) |
| 应用图标 · App icons | [SVG](dori.svg) · [PNG](../../packaging/release-dori.png) · [Windows](../../packaging/dori.ico) · [macOS](../../packaging/dori.icns) |
| 发布素材 · Release assets | [Dori.zip · GitHub Releases](https://github.com/Yang-Jiashu/ContextDock/releases/latest) |
| 首页 · Banners | [中文](../readme/frost-zh.webp) · [手机](../readme/frost-zh-compact.webp) · [English](../readme/frost-en.webp) · [Mobile](../readme/frost-en-compact.webp) |
| 《差一点》 · Film | [海报 · Poster](memory-graph.jpg) · [图谱片段 · Clip](memory-graph.webp) · [制作与素材来源 · Credits](film-credits.txt) |

深墨 Ink `#0D141B` · 象牙 Ivory `#F9F5EB` · 暖光 Apricot `#FFAD70`

海报和片段取自 60 秒宣传片。画面为虚构人物和隔离环境中的测试回放，原片图谱是根据当时的测试记录制作的动画。摄影素材来自 Pexels，演职人员未为产品代言。完整来源和制作范围见上方署名文件。

The poster and excerpt use the original 60-second film. It dramatizes an isolated test with fictional characters. Its graph sequences visualize that run’s records. The credits above list the Pexels footage and explain the test boundaries. No endorsement is implied.

Run the following from the repository root to regenerate platform icons and wordmarks from `lockup.svg`. These build tools are optional.

```sh
uv run --no-project --with skia-python --with pillow packaging/render_brand.py
```

## 同一条记忆 · One memory across two agents

<picture>
  <source media="(max-width: 600px)" srcset="../readme/graph-zh-compact.png">
  <img src="../readme/graph-zh.png" width="100%" alt="从 Codex 的答复，到 18:09 的记忆，再到 Claude 的复核">
</picture>

在[个人图谱](../graph.zh-CN.md)里，沿实线核对出发时间的来源，沿虚线查看哪次请求附上了它。首页使用同一份演示数据，界面截自 v3.3.0 网页应用，答复由脚本写入。

[English desktop](../readme/graph-en.png) · [Mobile](../readme/graph-en-compact.png) · [How to read the graph](../graph.md). The screenshots show the v3.3.0 web app with sample records and scripted replies.

The workflow draws on the [DocThinker workbench design](https://github.com/Yang-Jiashu/Doc-thinker/blob/4cf66d69c93b3fe910c5983ad2d8c73734e3a1b3/docs/WORKBENCH_PRODUCT_DESIGN.md). ContextDock keeps its own workspace. [File import](../bridges.md) is optional.

[返回首页](../../README.zh-CN.md) · [Home](../../README.md) · [许可条款 · License](../../LICENSE)
