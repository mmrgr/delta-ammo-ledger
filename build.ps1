$ErrorActionPreference = 'Stop'

pyinstaller --noconfirm --clean --onefile --windowed `
  --name '三角洲倒子弹账本' `
  --distpath 'release' `
  --workpath 'build/pyinstaller' `
  --specpath 'build' `
  'src/native_app.py'

Write-Host '构建完成：release/三角洲倒子弹账本.exe'
