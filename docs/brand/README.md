<p align="center">
  <img src="../../packaging/release-social-zh.png" width="100%" alt="ContextDock · 你忙的时候，也有人替你留心。">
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
| 《差一点》 · Film | [海报 · Poster](memory-graph.jpg) · [图谱片段 · Clip](memory-graph.webp) · [制作与素材来源 · Credits](film-credits.txt) |

深墨 Ink `#0D141B` · 象牙 Ivory `#F9F5EB` · 暖光 Apricot `#FFAD70`

海报和片段取自 60 秒宣传片。画面为虚构人物和隔离环境中的测试回放，原片图谱是根据当时的测试记录制作的动画。摄影素材来自 Pexels，演职人员未为产品代言。完整来源和制作范围见上方署名文件。

The poster and excerpt use the original 60-second film. It dramatizes an isolated test with fictional characters. Its graph sequences visualize that run’s records. The credits above list the Pexels footage and explain the test boundaries. No endorsement is implied.

Run the following from the repository root to regenerate platform icons and wordmarks from `lockup.svg`. These build tools are optional.

```sh
uv run --no-project --with skia-python --with pillow packaging/render_brand.py
```

## 从一张清单到一次交接

拍日出前，Claude 提醒你带镜头布。回到「今天」点「接着做」，选中拍摄目标，查看完成进度和下一步。勾选答复后可以先看交接文字，再追加到现有草稿。也可以单独把带镜头布的建议改成偏好，保留这句话的来历。

<p>
  <img src="../showcase/continuity-zh.png" width="365" alt="追加到草稿前核对目标、进度及引用的答复">
  <img src="../showcase/source-zh.png" width="365" alt="回看保存偏好时关联的原始问答">
</p>

## From a checklist to a handoff

Claude suggests a lens cloth for the morning dew. Use **Pick up** to bring the goal, its next step and an optional quote into a draft. Save the packing tip as a memory and keep a link back to the exchange. When you select that memory later, the link itself doesn't add the original exchange to the prompt.

<p>
  <img src="../showcase/continuity-en.png" width="365" alt="Review the goal, next step and optional quote before appending">
  <img src="../showcase/source-en.png" width="365" alt="Check the original question and the agent's reply">
</p>

Both walkthroughs use the web app with sample data and scripted replies. The workflow draws on the [DocThinker workbench design](https://github.com/Yang-Jiashu/Doc-thinker/blob/4cf66d69c93b3fe910c5983ad2d8c73734e3a1b3/docs/WORKBENCH_PRODUCT_DESIGN.md). ContextDock keeps its own workspace. [File import](../bridges.md) is optional.

[返回首页](../../README.zh-CN.md) · [Home](../../README.md) · [Apache 2.0](../../LICENSE)
