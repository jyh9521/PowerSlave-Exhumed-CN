# 《力之奴仆：重见天日》简体中文汉化

这是 PC 版《力之奴仆：重见天日》（*PowerSlave Exhumed*）的简体中文补丁工程。文本和字体是放进 `mods` 文件夹的模组包，过场动画的字幕需要替换三个视频文件，安装脚本会先备份原文件。仓库里只有工具、译文和文档，补丁要用自己的正版游戏在本地生成。

**当前状态：测试版。** 已在 Steam 版里载入全部 25 张地图，检查过菜单、提示、三段动画和拉美西斯的字幕，两个结局都能走到。检查时用控制台切换地图，还没有从头到尾正常通关一遍。范围见 [测试](docs/TESTING.md)。

## 安装

先按下文“从源码构建”生成补丁，再执行：

```powershell
python tools/install.py --game "<游戏目录>"
```

启动游戏时语言保持 English。补丁替换的是英文文本和英文版动画，选其他语言会显示该语言的原文。

脚本把模组包放进 `mods`，把三个原版动画备份到 `movies/original` 后换成带字幕的版本。没有构建动画时只安装模组包。卸载并还原动画：

```powershell
python tools/install.py --game "<游戏目录>" --restore
```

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

开发时使用 Steam 版（buildid 19569414）。GOG 版没有测试，构建时会核对所用文件的校验值，不一致就停止。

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

三个构建脚本都只读取游戏目录，结果写在 `dist/`。运行单元测试：

```powershell
python -m unittest discover -s tests
```

## 参与翻译

译文在 `locales/zh-CN/strings.tsv`，每行依次是条目名、文本类型、原文校验值和译文。动画和拉美西斯的字幕是 `locales/zh-CN/movies/` 和 `locales/zh-CN/ramses/` 下的 SRT 文件，每条一行。LOGO 由 `tools/logo.py` 绘制，成品在 `assets/logo-zh-CN.png`。译名见 [名词表](docs/GLOSSARY.md)，格式和引擎的限制见 [技术记录](docs/TECHNICAL.md)，游戏内检查步骤见 [测试](docs/TESTING.md)。反馈问题时请附截图和所在场景。

## 许可与致谢

- 代码使用 [MIT 许可](LICENSE)，译文和中文 LOGO 使用 [CC BY-SA 4.0](LICENSE-translations.md)。
- 补丁里的中文字形来自思源宋体和站酷庆科黄油体，均使用 SIL Open Font License 1.1。
- 中文 LOGO 的设计仿照原版，原版 LOGO、游戏及其素材的权利归原权利人所有。生成的补丁包含原版字体里的拉丁字形，带字幕的动画也包含原版画面和配音。公开分发前需要确认权利人的许可。
