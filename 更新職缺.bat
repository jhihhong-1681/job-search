@echo off
chcp 65001 > nul
echo =============================================
echo   林之紘 求職自動搜尋 - 開始執行
echo =============================================
cd /d "%~dp0"
python job_search.py
echo.
echo 完成！按任意鍵開啟 Excel...
pause > nul
start "" "林之紘_求職追蹤表.xlsx"
