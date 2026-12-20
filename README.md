# S100 扫描修复助手

适用于 SHARE S100 异常中断后，主包和辅助包仍为 .bag.active、索引尚未写入的项目。Windows 本地运行，无需联网或登录。独立开发，与设备厂商无隶属关系。

## 快速使用

1. 从仓库的 [Releases](https://github.com/Zeddddd/S100-Scan-Repair/releases/latest) 下载 S100Repair-Windows.zip，解压得到 S100Repair.exe 和 SHA256SUMS.txt。可用 PowerShell 执行 `Get-FileHash .\S100Repair.exe -Algorithm SHA256`，与 SHA256SUMS.txt 核对。程序未做代码签名。
2. 停止采集，等所有文件复制完成。保留设备原件和备份。
3. 打开程序，选择直接包含 project_info.json 的单次扫描目录，点击 **检查项目**。
4. 选择扫描目录以外的输出位置，按提示预留空间。点击 **生成修复副本**。等待完成后点击 **打开结果目录**。
5. 查看修复报告中的雷达帧数、照片数、尾部舍弃字节和轨迹时间差。只用生成的副本在官方软件中尝试导入，确认轨迹和点云质量后再使用。

## 支持范围

程序要求设备型号包含 S100，项目未标记完成，根目录有唯一的 all_*.bag.active，info 目录有唯一的 info_*.bag.active。两者均须为未压缩的 ROS BAG 2.0，索引位置为零。单个数据块上限为 512 MiB。

程序重建消息索引、连接表和分块目录，回读文件头和目录，按主包重新统计记录时长和照片数，并将副本标记为已完成。已有点云和其他配套文件随副本保留。遇到可识别的末尾截断时，仅保留完整记录。部分异常会中止处理。

- 正常项目自动跳过。遇到 .bag 与 .bag.active 并存时会停止。请在独立副本中核实文件来源，保留原件。
- 如果任务失败，输出目录中可能保留 partial 文件夹。不要将它作为已修复项目导入。
- 无法恢复未写入的数据、缺失的轨迹、设备日志或厂商签名，也不生成 PCD、LAS 或重新解算。索引校验通过不能保证官方软件接受项目或测量精度合格。

## 隐私

程序没有上传功能。修复报告省略源路径、项目名、设备编号和原始话题名。**修复副本仍保留原始影像、位置和设备信息。** 请勿将副本、报错截图或真实数据提交到仓库。

## 运行源码与测试

在 Windows 上使用 Python 3.12 和自带的 Tkinter。源码与 ICO 放在同一目录。测试只在临时目录构造模拟记录。

~~~powershell
python S100Repair.py
python -m unittest -v
~~~

## 构建单文件程序

~~~powershell
python -m pip install pyinstaller==6.22.3
python -m PyInstaller --onefile --windowed --noupx --clean --icon S100Repair.ico --add-data "S100Repair.ico;." S100Repair.py
~~~

生成文件位于 dist 目录。只发布经过检查的程序，避免共享构建日志、打包配置及本机路径。

