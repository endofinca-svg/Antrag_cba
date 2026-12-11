# Mitaka 含噪密钥表示研究 v1

日期：2026-12-02。对象：作者参考实现 espitau/Mitaka-EC22，提交 `7429ff97fe8054fc2289acbe497104f82c1790ab`，未掩码 binary64 FFT 签名密钥。

## 入口

- `Mitaka_cold_boot_research_v1.md`：完整中文研究稿，含形式化模型、证明、已运行的结构检查、正式实验计划和论文方案。
- `Mitaka_cold_boot_research_v1.tex`：由 Markdown 生成的可编辑 LaTeX 源文件。
- `Mitaka_cold_boot_research_v1.html`：带 MathML 公式的独立阅读版，可在支持 MathML 的浏览器中阅读或打印。
- `source_probe/`：固定源码的结构体大小、缓存恒等式与公钥/NTRU 关系验证。
- `pilot/`：一把公开测试基底上的带噪浮点前缀实验，以及 n=8 模 q 补全反例。
- `audit/`：四篇附件论文核对、源码细节和独立数学推导。
- `experiment_config.json`：正式研究的起始配置，属于实验设计，尚未执行完整密钥留出实验。

## 重现已完成结果

需要 Python 3、NumPy，以及 `source_probe` 的 gcc/libm。实验不需联网。

```bash
python3 source_probe/run_probe.py
python3 pilot/run_pilot.py
```

脚本使用相对自身文件的路径，产生本地探针构建目录与 JSON 结果。公开源码快照仅用于定位实现，原始版权声明保留于各源码文件。Sage 生成脚本附于 `source_probe/utility_scripts/`，本轮未运行其独立随机密钥生成；它不属于上述两个已完成的重现命令。

LaTeX 源文件尚未在本环境编译验证，需要 XeTeX 兼容引擎与 Noto Serif CJK SC、TeX Gyre Termes、DejaVu Sans Mono 字体。已检查 HTML 公式转换及正文内容；正文也可直接阅读 Markdown。

## 结果边界

两组源码探针使用公开固定速度测试密钥。前缀模拟只使用一把公开基底，不能据此推断跨密钥成功率，也未实现完整 f,g/F,G 恢复。小维数擦除例子不是 Mitaka 密钥生成。局部缩放缓存由 NumPy 计算，不与参考 C 的字节逐项等同。

研究稿区分：已验证的源码事实、带前提的数学命题、局部模拟结果、尚待正式验证的贡献假设。未声称物理冷启动验证、安全位数下降或优于既有攻击。
