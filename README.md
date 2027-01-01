# 《力之奴仆：重见天日》简体中文汉化

这是 PC 版《力之奴仆：重见天日》（*PowerSlave Exhumed*）的简体中文补丁工程。安装器只有一个 exe，在玩家的电脑上用玩家自己的游戏文件生成补丁并装好，不需要另外安装任何软件。仓库里有工具、译文和文档，不含游戏文件。

**当前状态：测试版。** 已在 Steam 版里载入全部 25 张地图，检查过菜单、提示、三段动画和拉美西斯的字幕，两个结局都能走到。检查时用控制台切换地图，还没有从头到尾正常通关一遍。范围见 [测试](docs/TESTING.md)。

## 安装

到 [Releases](https://github.com/jyh9521/PowerSlave-Exhumed-CN/releases) 下载安装器。退出游戏，运行后确认游戏目录，点“安装汉化”。需要 64 位的 Windows 10 或更新版本。给动画加字幕要用几十秒到几分钟，取决于处理器。

启动游戏时语言保持 English。补丁替换的是英文文本和英文版动画，选其他语言会显示该语言的原文。

安装器把两个模组包放进 `mods`，把三个原版动画备份到 `movies/original` 后换成带字幕的版本。卸载时再运行一次，点“恢复原版”。

## 覆盖范围

| 内容 | 状态 |
|---|---|
| 菜单、设置、提示、物品说明、地名、成就名称和说明 | 已翻译，共 356 条 |
| 中文字体 | 小号字体用思源宋体，大号字体用站酷庆科黄油体重绘成原版的蓝底金边 |
| 开场和结局动画 | 英文配音，已加中文字幕 |
| 拉美西斯的语音 | 英文配音，中文字幕放在单独的模组包 `PowerslaveCN-Ramses.kpf` 里 |
| 语言选项里的 “English”、制作人员名单、主菜单顶部的 “Powerslave”、启动时的 “Loading...”、存档位上的 “Time:” | 写在程序里，保留英文 |
| 标题画面 | 换成按原版风格重画的中文 LOGO，底图里被遮住的部分做了修补 |
| 纪念日标题图和手柄按键图标 | 保留原样 |

Steam 的成就列表由 Steam 提供，不受补丁影响。

开发时使用 Steam 版（buildid 19569414）。GOG 版没有测试，安装和构建时都会核对所用文件的校验值，不一致就停止。

## 从源码构建

需要 Python 3.12 或更新版本，以及放有下列两个字体文件的文件夹：

- `NotoSerifSC-VF.ttf`（[思源宋体可变字体](https://github.com/google/fonts/tree/main/ofl/notoserifsc)，下载 `NotoSerifSC[wght].ttf` 后改成这个文件名）
- `ZCOOLQingKeHuangYou-Regular.ttf`（[站酷庆科黄油体](https://github.com/google/fonts/tree/main/ofl/zcoolqingkehuangyou)）

在仓库根目录执行，`<游戏目录>` 和 `<字体目录>` 换成实际路径：

```powershell
python -m pip install -r requirements.txt
python tools/build.py --game "<游戏目录>" --fonts "<字体目录>"
```

模组包约半分钟生成。动画字幕另外构建，需要 `PATH` 里有带 libtheora 的 [FFmpeg](https://ffmpeg.org/)，用时几分钟：

```powershell
python tools/movies.py --game "<游戏目录>" --fonts "<字体目录>"
```

拉美西斯的字幕包约几秒生成。它改动了陵墓两张地图的脚本，如果进入陵墓时出错，删除 `mods/PowerslaveCN-Ramses.kpf` 就能恢复，其他译文不受影响：

```powershell
python tools/ramses.py --game "<游戏目录>" --fonts "<字体目录>"
```

三个构建脚本都只读取游戏目录，结果写在 `dist/`。不用安装器时，可以用脚本安装，加上 `--restore` 则恢复原版：

```powershell
python tools/install.py --game "<游戏目录>"
```

生成安装器前要先运行 `build.py` 和 `ramses.py`，还需要 Visual Studio 2022 生成工具的 C++ 组件。脚本会下载 zlib、libogg 和 libtheora 的源码并核对校验值：

```powershell
python tools/build_installer.py --version 1.0.0 --game "<游戏目录>" --fonts "<字体目录>"
```

运行单元测试，安装器的测试在生成安装器之后才会执行，并且需要 FFmpeg：

```powershell
python -m unittest discover -s tests
```

## 参与翻译

译文在 `locales/zh-CN/strings.tsv`，每行依次是条目名、文本类型、原文校验值和译文。动画和拉美西斯的字幕是 `locales/zh-CN/movies/` 和 `locales/zh-CN/ramses/` 下的 SRT 文件，每条一行。LOGO 由 `tools/logo.py` 绘制，成品在 `assets/logo-zh-CN.png`。译名见 [名词表](docs/GLOSSARY.md)，格式和引擎的限制见 [技术记录](docs/TECHNICAL.md)，游戏内检查步骤见 [测试](docs/TESTING.md)。反馈问题时请附截图和所在场景。

## 许可与致谢

- 代码使用 [MIT 许可](LICENSE)，译文和中文 LOGO 使用 [CC BY-SA 4.0](LICENSE-translations.md)。
- 补丁里的中文字形来自思源宋体和站酷庆科黄油体，均使用 SIL Open Font License 1.1。
- 安装器使用 zlib、libogg 和 libtheora，许可文本见 [LICENSE-third-party.txt](LICENSE-third-party.txt)。
- 中文 LOGO 的设计仿照原版，原版 LOGO、游戏及其素材的权利归原权利人所有。安装器不带原版文件。装好后的模组包含有原版字体里的拉丁字形，带字幕的动画含有原版画面和配音，这些生成的文件不要公开分发。
