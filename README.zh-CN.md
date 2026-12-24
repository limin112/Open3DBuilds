<p align="center"><img src="skills/open3dbuilds/assets/icon.svg" width="72" alt=""></p>
<h1 align="center">Open3DBuilds</h1>
<p align="center">智能体设计零件，你看着它一步步建成，哪里要改就点哪里。</p>
<p align="center"><a href="README.md">English</a> · <b>简体中文</b></p>

![画布上一步步建成一对齿轮，随后在拨柄上批注，拨柄变高](docs/images/demo.zh.gif)

<p align="center">使用视频（点击下载）：<a href="docs/video/usage-30s.zh-en.mp4?raw=true">30 秒，中英字幕</a> · <a href="docs/video/usage.zh.mp4?raw=true">97 秒，中文字幕</a></p>

Open3DBuilds 是给 Claude Code、Codex 等编程智能体用的技能。你说想打印什么，智能体写出参数化 CAD 模型，浏览器里的画布同步显示每一步操作：板子长出来，孔打穿，边倒圆。

- **看着它长出来。** 零件按操作逐个出现。你的视角不会跳动，时间线可以回到任何一步。
- **指着说。** 点一下模型，写“这里再圆一点”。智能体会收到这句话，以及是哪个零件、哪个位置。它正在等你时，会马上开始改。
- **直接拖参数。** 几秒内重建，不用经过智能体。
- **问题早发现。** 重叠的零件变红。配合间隙、壁厚和机型尺寸每一步都检查。
- **拿去打印。** 导出排好盘的 3MF、STL，给其他 CAD 软件用的 STEP，板材零件的 1:1 模板，以及备料表和装配步骤。
- **东西是你的。** 全部在本机运行，存成普通文件夹：看得懂的 CadQuery 代码、开放格式、带编号的版本。不需要账号。

## 安装

需要 Python 3.9 以上、[uv](https://docs.astral.sh/uv/)（或 Python 3.12）和较新的浏览器。第一次设计时会在后台安装 CAD 引擎，要几分钟，占 1.4 GB，只装一次。

**Claude Code**

```
claude plugin marketplace add limin112/Open3DBuilds
claude plugin install open3dbuilds@open3dbuilds
```

**Codex 和其他支持技能的智能体**

```
git clone https://github.com/limin112/Open3DBuilds
mkdir -p ~/.agents/skills
cp -R Open3DBuilds/skills/open3dbuilds ~/.agents/skills/
```

不用插件的 Claude Code，把同一个文件夹复制到 `~/.claude/skills/`。

## 使用

告诉智能体你要什么。给出实际尺寸和打印机型号，结果会更好。

> 做一个夹在 25 mm 厚桌沿上的挂钩，能挂背包。我用拓竹 P1S。

> 这是坏掉的电池盖，旁边放了尺子。帮我做一个新的。

> 把 bracket.step 改成用 M5 螺丝的版本，再加长 10 mm。

画布会自动打开，顶部写着智能体正在做什么。随时可以批注，智能体在下一步读取。

![在拨柄上批注](docs/images/note.zh.png)

设计完成后，**发布版本**会运行全部检查并导出文件。**工作台**打开已发布的版本，可以测量、剖切、播放运动、为别的打印机重新排盘。同一个页面也以 `index.html` 存在工程文件夹里，断网也能用。

![打印盘](docs/images/plates.zh.png)

### 不用智能体

命令也可以手动运行：

```sh
alias open3dbuilds="python3 $PWD/skills/open3dbuilds/scripts/cli.py"
open3dbuilds open ~/gears --title "双齿轮"
open3dbuilds init ~/gears --example gears
open3dbuilds step ~/gears
```

改动 `~/gears/design.py`，再运行一次 `step`。

## 工作原理

```mermaid
flowchart LR
    agent([智能体]) -- 编写 --> design[design.py]
    agent -- step、build --> engine[CAD 引擎]
    design --> engine
    engine -- 操作和检查结果 --> live[(.live 文件夹)]
    live --> canvas([浏览器画布])
    canvas -- 批注和参数 --> live
    live -- 批注 --> agent
```

引擎用 [CadQuery](https://github.com/CadQuery/cadquery) 运行设计，并从代码中读出每个零件的建模历史，只把变化的部分发给画布。引擎和画布之间只有一个文件夹，里面是日志和网格文件，格式见 [docs/protocol.md](docs/protocol.md)（英文）。其他程序也可以写入。

## 局限

- 检查只针对几何形状：能发现碰撞、间隙不足和超出打印范围，不能证明强度足够或手感合适。请先打印试件。
- 不切片，也不连接打印机。3MF 需要在你的切片软件里打开。
- 适合有尺寸要求的零件，不适合手办和有机造型。
- 目前只在 macOS 上实际用过，测试在 Chromium、Firefox 和 WebKit（Safari 的内核）中都通过。Linux 和 Windows 上的自动测试也通过（Chromium），但还没有人反馈过实际使用情况，欢迎告诉我们。
- `design.py` 是程序，以你的权限运行。打开别人的工程前请先读一遍。见 [SECURITY.md](SECURITY.md)（英文）。

## 相关项目

- [agentcad](https://github.com/jdilla1277/agentcad)：面向智能体的 CAD 命令行工具和 MCP 服务，有查看器和定位评论。
- [text-to-cad](https://github.com/earthtojake/text-to-cad)：用智能体设计实物的热门技能集合。
- [build123d-mcp](https://github.com/pzfreo/build123d-mcp)：以 MCP 服务形式提供 build123d。
- [OCP CAD Viewer](https://github.com/bernhard-42/vscode-ocp-cad-viewer)：自己写 CadQuery 或 build123d 时用的查看器。

## 参与

现在最需要的是在其他系统、打印机和切片软件上的测试反馈。运行测试的方法和代码结构见 [CONTRIBUTING.md](CONTRIBUTING.md)（英文）。

Open3DBuilds 是独立项目，与 Anthropic、OpenAI 和各打印机厂商没有隶属关系。

[Apache License 2.0](LICENSE)。使用的第三方软件见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
