@echo off
REM Push to GitHub for Render Deployment
REM Run from: C:\Users\aashish\Downloads\AI-Tool-Stack

echo ============================================
echo Pushing AI-Tool-Stack to GitHub for Render
echo ============================================

REM Check if git is initialized
if not exist .git (
    echo Initializing git repository...
    git init
)

REM Add all files (respects .gitignore)
echo Adding files...
git add .

REM Check status
echo.
echo Git status:
git status --short

REM Commit
echo.
echo Committing...
set /p COMMIT_MSG="Enter commit message (or press Enter for default): "
if "%COMMIT_MSG%"=="" set COMMIT_MSG=Deploy to Render: FastAPI + Streamlit + SQLite

git commit -m "%COMMIT_MSG%"

REM Check for remote
echo.
git remote -v | findstr origin >nul
if errorlevel 1 (
    echo No 'origin' remote found.
    set /p REPO_URL="Enter GitHub repo URL (https://github.com/USER/REPO.git): "
    git remote add origin %REPO_URL%
)

REM Push
echo.
echo Pushing to GitHub...
git branch -M main
git push -u origin main

echo.
echo ============================================
echo Done! Now go to https://dashboard.render.com
echo Click "New +" > "Blueprint" > Connect your repo
echo ============================================
pause