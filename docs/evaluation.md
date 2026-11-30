# 用自己的已核对题集评测

先准备 30–100 道有可靠标准答案、涵盖本课程题型的练习题。不要用这几道题来反复调整提示词后再把同一批成绩当作泛化准确率；另留一批未参与调整的题做验证。图片应只包含一道题，清楚显示题干和选项。

JSONL 每行一个对象，例如：

```json
{"id":"demo-choice","mode":"choice","question":"单选题：2+2=？A.3 B.4 C.5 D.6","expected":"B"}
{"id":"demo-image","mode":"choice","question":"","image":"question.png","expected":"B"}
{"id":"demo-fill","mode":"fill","question":"填空题：6×7=____。","expected":["42","四十二"]}
```

```powershell
.\.venv\Scripts\python.exe scripts\evaluate.py private\my-course.jsonl --course 统计学 --output build\my-evaluation.json
```

添加 `--strict` 可测试严格课件模式。结果和题集只保存在本机，`private`、`build` 均不提交。脚本按去空白/末尾句号的精确匹配评分，适用于短答案，不适合自动评判论述题；论述题请按教师评分标准人工核对事实、要点和遗漏。

报告按“模型自评高/中/低”分别计数，帮助发现高信心答错的情况；它不会把自评转换成一个未经验证的概率。少量样题全对，也不能推断之后题目 100% 正确。分别测有课件/无课件、清晰截图/复杂公式、冷启动/预热，才能判断真正薄弱的环节。
