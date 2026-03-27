@echo off
REM 测试 Qwen 模型
echo ============================================================
echo 测试 Qwen 模型
echo ============================================================

cd /d f:\satellite_sim

echo.
echo [1/3] 测试单个问题 (detect-solar-001)
python run_eval.py --problem detect-solar-001 --model qwen-max

echo.
echo ============================================================
echo 测试完成
echo ============================================================
pause
