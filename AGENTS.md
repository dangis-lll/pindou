# Python 开发约定

## Python 环境

- 需要运行 Python 代码时，默认使用 `conda` 的 `pt` 虚拟环境。
- 推荐命令形式：

```powershell
conda run -n pt python path\to\script.py
```

- 现在的开发环境是windows和powershell，注意中文和字符转义

## 依赖版本

- 优先使用 `pt` 环境中已经安装的依赖版本。
- 不要随意升级、降级或重新安装 Python 包。
- 只有在现有版本明确无法满足任务时，才考虑变更依赖，并在说明中写清楚原因、影响和风险。


## 开发原则

- 利用第一性原理，以实现任务和功能为导向

