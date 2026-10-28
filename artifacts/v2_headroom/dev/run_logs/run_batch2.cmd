@echo off
cd /d "C:\Users\bouda\Desktop\PI2\callverse-workforce-rl"
"C:\Users\bouda\Desktop\PI2\callverse-workforce-rl\.venv\Scripts\python.exe" artifacts\v2_headroom\dev\run_logs\branches_driver.py batch2 robust_B1 robust_B2 1> artifacts\v2_headroom\dev\run_logs\batch2.log 2> artifacts\v2_headroom\dev\run_logs\batch2.err
