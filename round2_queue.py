"""Local continuation independent of the chat. Never replaces live weights."""
import ctypes,sys,subprocess,time,json,csv,html,traceback,os
from pathlib import Path
from datetime import datetime
out=Path('review/round2')
def status(stage, terminal=False):
    # A reader on Windows may temporarily deny replacement. Reporting is
    # best-effort and must never interrupt a child process or its supervisor.
    for attempt in range(10 if terminal else 4):
        try:
            _status(stage)
            return True
        except Exception as exc:
            print(f'Status update deferred: {exc}',file=sys.stderr,flush=True)
            time.sleep(min(.15 * 2**attempt, 3))
    return False

def _status(stage):
    lines=[stage,datetime.now().strftime('%d.%m.%Y %H:%M:%S')]
    for name,total in [('round2',40),('round2_plus',12)]:
        p=Path('training/runs')/name/'results.csv'
        if p.exists():
            with p.open() as f:rows=list(csv.DictReader(f))
            lines.append(f'{name} — завершено эпох {len(rows)} из {total} максимум')
    for name in ['early','phase1','final','control']:
        p=out/(name+'.json')
        if p.exists():
            obj=json.loads(p.read_text())
            lines.extend(['',name+(' — контроль' if name=='control' else ' — подбор на данных разработки')])
            for group,a in obj['baseline'].items():
                b=obj['selected'][group]
                lines.append(f"{group}  ·  Macro F1 {a['macro_f1']:.3f} → {b['macro_f1']:.3f}  ·  точный счёт {a['exact_four']} → {b['exact_four']} из {a['images']}")
    content=html.escape('\n'.join(lines))
    p=out/f'status.{os.getpid()}.tmp'
    p.write_text('<!doctype html><html lang="ru"><meta charset="utf-8"><meta http-equiv="refresh" content="20"><title>Обучение модели</title><style>body{background:#12202a;color:#eef5fa;margin:5vw;font:18px system-ui}pre{font:inherit;line-height:1.65;white-space:pre-wrap}</style><h1>Обучение детектора</h1><pre>'+content+'</pre></html>',encoding='utf-8')
    p.replace(out/'status.html')
def run(stage,*args):
    proc=subprocess.Popen([sys.executable,'-u',*args],creationflags=subprocess.CREATE_NO_WINDOW,stdout=sys.stdout,stderr=sys.stderr)
    while proc.poll() is None:
        status(stage);time.sleep(15)
    if proc.returncode:raise RuntimeError(' '.join(args)+' exit '+str(proc.returncode))
def main():
    if sys.argv[1]=='--finish':
        return finish()
    from ctypes import wintypes
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.OpenProcess.restype=wintypes.HANDLE
    handle=k.OpenProcess(0x100000|0x1000,False,int(sys.argv[1]))
    if not handle:raise ctypes.WinError(ctypes.get_last_error())
    h=wintypes.HANDLE(handle)
    while k.WaitForSingleObject(h,0)==258:
        status('Этап 1 · Обучение на 353 фотографиях');time.sleep(15)
    code=wintypes.DWORD()
    if not k.GetExitCodeProcess(h,ctypes.byref(code)) or code.value:raise RuntimeError('Основной запуск прерван')
    k.CloseHandle(h)
    run('Сравнение после первого этапа','round2_eval.py','phase1')
    run('Этап 2 · Дообучение со смешанными сценами','train_round2_plus.py')
    finish()

def finish():
    run('Выбор настроек','round2_eval.py','final')
    run('Проверка на свежей серии','round2_eval.py','eval')
    run('Проверка кандидата в приложении','round2_package.py')
    status('Готово. Кандидат проверен. Основная версия сохранена. Для сравнения запусти try_round2.cmd и открой http://127.0.0.1:8766',terminal=True)

if __name__=='__main__':
    try:main()
    except Exception:
        status('Ошибка · '+traceback.format_exc(),terminal=True);raise

