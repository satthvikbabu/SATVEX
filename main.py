import tkinter as tk
import threading
import queue
import pathlib
import sys
import webbrowser
import subprocess
from tkinter import ttk, messagebox
from datetime import datetime, date
from database import initialize_database
from features.tasks import add_task,get_tasks,complete_task,reopen_task,delete_task,find_task_by_title
from features.notes import add_note,get_notes,find_note_by_title,delete_note
from features.reminders import add_reminder,get_reminders,find_reminder_by_title,complete_reminder,delete_reminder
from features.notifications import check_reminders
from ai.assistant import stream_ai,understand_command
from features.memory import save_memory, get_memories, delete_memory
from features.chat_history import new_conversation, list_conversations, add_message, get_messages, rename_conversation, delete_conversation

BG="#0f1117"; SIDE="#151922"; CARD="#181d27"; BLUE="#315efb"; MUTED="#9aa3b2"; WHITE="#f4f6fb"; GREEN="#238636"; RED="#b42318"

class SatvexApp:
    def __init__(self,root):
        self.root=root
        self.ai_queue=queue.Queue()
        self.ai_busy=False
        self.chat_history=[]
        self.current_conversation_id=None
        self.voice_enabled=False
        self.ai_poll_scheduled=False
        root.title("SATVEX | Your Personal Productivity System")
        root.geometry("1180x780")
        self.app_icon = tk.PhotoImage(file=str(pathlib.Path(__file__).resolve().parent / "assets" / "satvex_logo.png"))
        root.iconphoto(True, self.app_icon)
        root.minsize(950,620)
        root.configure(bg=BG)
        initialize_database()
        self.build_sidebar()
        self.main=tk.Frame(root,bg=BG)
        self.main.pack(side="left",fill="both",expand=True)
        self.show_ai()
        self.check_notifications()

    def build_sidebar(self):
        side=tk.Frame(self.root,bg=SIDE,width=255)
        side.pack(side="left",fill="y"); side.pack_propagate(False)
        tk.Label(side,text="SATVEX",font=("Segoe UI",22,"bold"),fg=WHITE,bg=SIDE).pack(anchor="w",padx=18,pady=(18,0))
        tk.Label(side,text="Your work. Your intelligence.",font=("Segoe UI",8),fg=MUTED,bg=SIDE).pack(anchor="w",padx=20,pady=(0,14))
        self.button(side,"＋  New chat",self.new_chat,"#315efb").pack(fill="x",padx=12,pady=(0,8))
        self.button(side,"⌕  Search conversations",self.search_conversations,"#303746").pack(fill="x",padx=12,pady=3)
        self.button(side,"◎  Search the web",self.show_web_search,"#303746").pack(fill="x",padx=12,pady=3)
        nav=tk.Frame(side,bg=SIDE); nav.pack(fill="both",expand=True,padx=8,pady=5)
        groups=[
            ("WORKSPACE",[("Dashboard",self.show_dashboard),("Tasks",self.show_tasks),("Daily Planner",self.show_planner),("Calendar",self.show_calendar),("Reminders",self.show_reminders),("Analytics",self.show_analytics)]),
            ("KNOWLEDGE",[("Notes",self.show_notes),("AI Memory",self.show_memory),("File Assistant",self.show_file_assistant)]),
            ("AI TOOLS",[("AI Chat",self.show_ai),("Study Assistant",self.show_study_assistant),("Coding Assistant",self.show_coding_assistant),("Data Analyst",self.show_data_analyst),("Voice Assistant",self.show_ai)]),
            ("SYSTEM",[("Quick Controls",self.show_system_control),("Settings & Backup",self.show_settings)])
        ]
        self.nav_groups={}
        for heading,items in groups:
            header=tk.Button(nav,text="▾  "+heading,anchor="w",command=lambda h=heading:self.toggle_nav_group(h),
                font=("Segoe UI",8,"bold"),fg="#8e9aaa",bg=SIDE,activebackground=SIDE,relief="flat",bd=0,padx=10,pady=9)
            header.pack(fill="x")
            box=tk.Frame(nav,bg=SIDE); box.pack(fill="x")
            self.nav_groups[heading]=(box,True)
            for label,fn in items:
                tk.Button(box,text=label,command=fn,anchor="w",font=("Segoe UI",10),
                    fg="#d7dbe3",bg=SIDE,activebackground="#242a36",activeforeground="white",
                    relief="flat",bd=0,padx=25,pady=7).pack(fill="x")
        tk.Label(side,text="RECENT CHATS",font=("Segoe UI",8,"bold"),fg="#8e9aaa",bg=SIDE).pack(anchor="w",padx=18,pady=(8,4))
        self.history_frame=tk.Frame(side,bg=SIDE); self.history_frame.pack(fill="x",padx=8)
        self.refresh_chat_list()
        tk.Button(side,text="⚙  Settings",command=self.show_settings,anchor="w",font=("Segoe UI",10),
            fg="#d7dbe3",bg=SIDE,activebackground="#242a36",relief="flat",bd=0,padx=18,pady=10).pack(fill="x",side="bottom",padx=8,pady=8)

    def toggle_nav_group(self,heading):
        box,opened=self.nav_groups[heading]
        if opened: box.pack_forget()
        else: box.pack(fill="x")
        self.nav_groups[heading]=(box,not opened)

    def refresh_chat_list(self):
        if not hasattr(self,"history_frame"): return
        for child in self.history_frame.winfo_children(): child.destroy()
        for cid,title,created,updated in list_conversations(8):
            item=tk.Button(self.history_frame,text="  "+title[:27],anchor="w",command=lambda x=cid:self.load_conversation(x),
                font=("Segoe UI",9),fg="#c6ced9",bg=SIDE,activebackground="#242a36",
                relief="flat",bd=0,padx=8,pady=5)
            item.pack(fill="x")
            item.bind("<Button-3>",lambda event,x=cid:self.chat_context_menu(event,x))

    def chat_context_menu(self,event,cid):
        menu=tk.Menu(self.root,tearoff=0)
        menu.add_command(label="Rename conversation",command=lambda:self.rename_chat_dialog(cid))
        menu.add_command(label="Delete conversation",command=lambda:self.delete_chat_confirm(cid))
        menu.tk_popup(event.x_root,event.y_root)

    def rename_chat_dialog(self,cid):
        from tkinter import simpledialog
        title=simpledialog.askstring("Rename chat","Enter a conversation name:",parent=self.root)
        if title and title.strip():
            rename_conversation(cid,title.strip()[:80]); self.refresh_chat_list()

    def delete_chat_confirm(self,cid):
        if messagebox.askyesno("Delete conversation","Permanently delete this conversation?"):
            delete_conversation(cid)
            if self.current_conversation_id==cid: self.current_conversation_id=None; self.chat_history=[]
            self.refresh_chat_list()
            if self.current_conversation_id is None: self.show_dashboard()

    def clear(self):
        for w in self.main.winfo_children(): w.destroy()

    def heading(self,title,subtitle=None):
        tk.Label(self.main,text=title,font=("Segoe UI",27,"bold"),fg=WHITE,bg=BG).pack(anchor="w",padx=36,pady=(28,4))
        if subtitle: tk.Label(self.main,text=subtitle,font=("Segoe UI",10),fg=MUTED,bg=BG).pack(anchor="w",padx=38,pady=(0,18))

    def button(self,parent,text,fn,color=BLUE):
        return tk.Button(parent,text=text,command=fn,font=("Segoe UI",9,"bold"),fg="white",bg=color,activebackground=color,relief="flat",padx=13,pady=7)

    def card(self,parent):
        f=tk.Frame(parent,bg=CARD); f.pack(fill="x",padx=36,pady=5); return f

    def check_notifications(self):
        try: check_reminders()
        except Exception as e: print("Reminder check:",e)
        self.root.after(30000,self.check_notifications)

    def show_dashboard(self):
        self.clear(); self.heading("Dashboard","Your productivity at a glance.")
        tasks=get_tasks(); notes=get_notes(); reminders=get_reminders()
        total=len(tasks); done=sum(1 for t in tasks if t[5]); pending=total-done
        upcoming=sum(1 for r in reminders if not r[3])
        row=tk.Frame(self.main,bg=BG); row.pack(fill="x",padx=36,pady=12)
        for label,value in [("TOTAL TASKS",total),("COMPLETED",done),("PENDING",pending),("SAVED NOTES",len(notes)),("REMINDERS",upcoming)]:
            box=tk.Frame(row,bg=CARD,width=130,height=88); box.pack(side="left",padx=(0,9)); box.pack_propagate(False)
            tk.Label(box,text=label,font=("Segoe UI",8,"bold"),fg=MUTED,bg=CARD).pack(anchor="w",padx=10,pady=(14,2))
            tk.Label(box,text=str(value),font=("Segoe UI",22,"bold"),fg=WHITE,bg=CARD).pack(anchor="w",padx=10)
        tk.Label(self.main,text="Recent tasks",font=("Segoe UI",15,"bold"),fg=WHITE,bg=BG).pack(anchor="w",padx=36,pady=(18,8))
        self.task_cards(tasks[:5],self.main,compact=True)
        tk.Label(self.main,text="Next reminders",font=("Segoe UI",15,"bold"),fg=WHITE,bg=BG).pack(anchor="w",padx=36,pady=(12,5))
        for r in [x for x in reminders if not x[3]][:3]:
            tk.Label(self.main,text=f"• {r[1]}   —   {r[2]}",font=("Segoe UI",10),fg="#d7dbe3",bg=BG).pack(anchor="w",padx=42,pady=3)

    def task_cards(self,tasks,parent=None,compact=False):
        parent=parent or self.main
        if not tasks:
            tk.Label(parent,text="No tasks yet. Add your first task.",fg=MUTED,bg=BG).pack(anchor="w",padx=40,pady=12); return
        for t in tasks:
            tid,title,desc,priority,deadline,done=t
            row=tk.Frame(parent,bg=CARD); row.pack(fill="x",padx=36,pady=4)
            info=f"{title}   •   {priority}"
            if deadline: info+=f"   •   Due: {deadline}"
            if done: info+="   ✓ Completed"
            tk.Label(row,text=info,fg="#7dff9b" if done else WHITE,bg=CARD,font=("Segoe UI",10,"bold"),anchor="w").pack(side="left",fill="x",expand=True,padx=13,pady=12)
            if not compact:
                if not done: self.button(row,"Complete",lambda x=tid:(complete_task(x),self.show_tasks()),GREEN).pack(side="right",padx=4)
                else: self.button(row,"Reopen",lambda x=tid:(reopen_task(x),self.show_tasks()),"#586174").pack(side="right",padx=4)
                self.button(row,"Delete",lambda x=tid:self.confirm_delete_task(x),RED).pack(side="right",padx=8)

    def confirm_delete_task(self,tid):
        if messagebox.askyesno("Delete task","Delete this task?"): delete_task(tid); self.show_tasks()

    def show_tasks(self):
        self.clear(); self.heading("Tasks","Create, prioritize and track your work.")
        bar=tk.Frame(self.main,bg=BG); bar.pack(anchor="w",padx=36,pady=(0,12))
        self.button(bar,"+ Add Task",self.open_task).pack(side="left")
        self.task_cards(get_tasks())

    def open_task(self):
        w=tk.Toplevel(self.root); w.title("Add Task"); w.geometry("420x390"); w.configure(bg=SIDE); w.transient(self.root)
        entries={}
        for label,key in [("Task title","title"),("Description","description"),("Deadline (YYYY-MM-DD, optional)","deadline")]:
            tk.Label(w,text=label,fg=WHITE,bg=SIDE).pack(anchor="w",padx=25,pady=(15,4))
            e=tk.Entry(w,font=("Segoe UI",11),width=42); e.pack(padx=25); entries[key]=e
        tk.Label(w,text="Priority",fg=WHITE,bg=SIDE).pack(anchor="w",padx=25,pady=(15,4))
        priority=ttk.Combobox(w,values=["Low","Medium","High"],state="readonly"); priority.set("Medium"); priority.pack(anchor="w",padx=25)
        def save():
            title=entries["title"].get().strip(); deadline=entries["deadline"].get().strip()
            if not title: messagebox.showwarning("SATVEX","Enter a task title."); return
            if deadline:
                try: datetime.strptime(deadline,"%Y-%m-%d")
                except ValueError: messagebox.showwarning("SATVEX","Deadline must be YYYY-MM-DD."); return
            add_task(title,entries["description"].get(),priority.get(),deadline)
            w.destroy(); self.show_tasks()
        self.button(w,"Save Task",save).pack(pady=22)

    def show_notes(self):
        self.clear(); self.heading("Notes","Save ideas, class notes and useful information.")
        top=tk.Frame(self.main,bg=BG); top.pack(fill="x",padx=36,pady=(0,12))
        search=tk.Entry(top,font=("Segoe UI",11),width=30); search.pack(side="left",ipady=7)
        self.button(top,"Search",lambda:self.render_notes(search.get())).pack(side="left",padx=7)
        self.button(top,"+ Add Note",self.open_note).pack(side="left",padx=7)
        self.notes_area=tk.Frame(self.main,bg=BG); self.notes_area.pack(fill="both",expand=True)
        self.render_notes()

    def render_notes(self,query=""):
        for w in self.notes_area.winfo_children(): w.destroy()
        notes=get_notes(query)
        if not notes: tk.Label(self.notes_area,text="No matching notes found.",fg=MUTED,bg=BG).pack(anchor="w",padx=40,pady=12)
        for n in notes:
            nid,title,content,created=n
            row=tk.Frame(self.notes_area,bg=CARD); row.pack(fill="x",padx=36,pady=5)
            body=tk.Frame(row,bg=CARD); body.pack(side="left",fill="x",expand=True,padx=13,pady=10)
            tk.Label(body,text=title,font=("Segoe UI",11,"bold"),fg=WHITE,bg=CARD).pack(anchor="w")
            tk.Label(body,text=content[:350],font=("Segoe UI",9),fg="#c4cad4",bg=CARD,wraplength=650,justify="left").pack(anchor="w",pady=4)
            self.button(row,"Delete",lambda x=nid:self.delete_note_confirm(x),RED).pack(side="right",padx=10)

    def delete_note_confirm(self,nid):
        if messagebox.askyesno("Delete note","Delete this note?"): delete_note(nid); self.show_notes()

    def open_note(self):
        w=tk.Toplevel(self.root); w.title("Add Note"); w.geometry("480x430"); w.configure(bg=SIDE)
        tk.Label(w,text="Note title",fg=WHITE,bg=SIDE).pack(anchor="w",padx=22,pady=(18,4))
        title=tk.Entry(w,font=("Segoe UI",11)); title.pack(fill="x",padx=22)
        tk.Label(w,text="Content",fg=WHITE,bg=SIDE).pack(anchor="w",padx=22,pady=(14,4))
        content=tk.Text(w,height=12,font=("Segoe UI",10),wrap="word"); content.pack(fill="both",expand=True,padx=22)
        def save():
            if not title.get().strip() or not content.get("1.0","end").strip(): messagebox.showwarning("SATVEX","Enter a title and content."); return
            add_note(title.get(),content.get("1.0","end").strip()); w.destroy(); self.show_notes()
        self.button(w,"Save Note",save).pack(pady=15)

    def show_reminders(self):
        self.clear(); self.heading("Reminders","Schedule alerts. Times use your computer's local time.")
        bar=tk.Frame(self.main,bg=BG); bar.pack(anchor="w",padx=36,pady=(0,12))
        self.button(bar,"+ Add Reminder",self.open_reminder).pack(side="left")
        reminders=get_reminders()
        if not reminders: tk.Label(self.main,text="No reminders yet.",fg=MUTED,bg=BG).pack(anchor="w",padx=40,pady=15)
        for r in reminders:
            rid,title,when,done=r; row=tk.Frame(self.main,bg=CARD); row.pack(fill="x",padx=36,pady=5)
            tk.Label(row,text=f"{title}   •   {when}"+("   ✓ Completed" if done else ""),fg="#7dff9b" if done else WHITE,bg=CARD,font=("Segoe UI",10,"bold")).pack(side="left",padx=13,pady=13)
            if not done: self.button(row,"Complete",lambda x=rid:(complete_reminder(x),self.show_reminders()),GREEN).pack(side="right",padx=4)
            self.button(row,"Delete",lambda x=rid:self.delete_reminder_confirm(x),RED).pack(side="right",padx=8)

    def delete_reminder_confirm(self,rid):
        if messagebox.askyesno("Delete reminder","Delete this reminder?"): delete_reminder(rid); self.show_reminders()

    def open_reminder(self):
        w=tk.Toplevel(self.root); w.title("Add Reminder"); w.geometry("420x300"); w.configure(bg=SIDE)
        tk.Label(w,text="Reminder title",fg=WHITE,bg=SIDE).pack(pady=(24,5))
        title=tk.Entry(w,width=38,font=("Segoe UI",11)); title.pack()
        tk.Label(w,text="Date and time (YYYY-MM-DD HH:MM)",fg=WHITE,bg=SIDE).pack(pady=(18,5))
        when=tk.Entry(w,width=38,font=("Segoe UI",11)); when.pack()
        tk.Label(w,text="Example: 2026-12-01 18:30",fg=MUTED,bg=SIDE).pack(pady=5)
        def save():
            name=title.get().strip(); value=when.get().strip()
            if not name: messagebox.showwarning("SATVEX","Enter a reminder title."); return
            try:
                dt=datetime.strptime(value,"%Y-%m-%d %H:%M")
                if dt <= datetime.now(): messagebox.showwarning("SATVEX","Choose a future date and time."); return
            except ValueError: messagebox.showwarning("SATVEX","Use YYYY-MM-DD HH:MM."); return
            add_reminder(name,value); w.destroy(); self.show_reminders()
        self.button(w,"Save Reminder",save).pack(pady=25)

    def show_calendar(self):
        self.clear(); self.heading("Calendar / Agenda","Events, task deadlines and upcoming reminders.")
        bar=tk.Frame(self.main,bg=BG); bar.pack(anchor="w",padx=36,pady=(0,10))
        self.button(bar,"＋ Add event",self.open_event).pack(side="left")
        from database import get_connection
        with get_connection() as conn:
            events=[tuple(r) for r in conn.execute("SELECT id,title,event_date,details FROM events ORDER BY event_date")]
        items=[]
        for t in get_tasks():
            if not t[5] and t[4]: items.append((t[4],"Task",t[1]))
        for r in get_reminders():
            if not r[3]: items.append((r[2],"Reminder",r[1]))
        for e in events: items.append((e[2],"Event",e[1]+" — "+(e[3] or "")))
        items.sort(key=lambda x:x[0])
        if not items: tk.Label(self.main,text="Your agenda is clear. Add an event or schedule a task.",fg=MUTED,bg=BG).pack(anchor="w",padx=40,pady=15)
        for when,kind,title in items:
            row=tk.Frame(self.main,bg=CARD); row.pack(fill="x",padx=36,pady=4)
            tk.Label(row,text=f"{when}   •   {kind}   •   {title}",fg=WHITE,bg=CARD,font=("Segoe UI",10)).pack(anchor="w",padx=14,pady=12)

    def open_event(self):
        w=tk.Toplevel(self.root); w.title("Add Calendar Event"); w.geometry("440x350"); w.configure(bg=SIDE); w.transient(self.root)
        tk.Label(w,text="Event title",fg=WHITE,bg=SIDE).pack(anchor="w",padx=24,pady=(20,4))
        title=tk.Entry(w,font=("Segoe UI",11)); title.pack(fill="x",padx=24)
        tk.Label(w,text="Date and time (YYYY-MM-DD HH:MM)",fg=WHITE,bg=SIDE).pack(anchor="w",padx=24,pady=(14,4))
        when=tk.Entry(w,font=("Segoe UI",11)); when.pack(fill="x",padx=24)
        tk.Label(w,text="Details (optional)",fg=WHITE,bg=SIDE).pack(anchor="w",padx=24,pady=(14,4))
        details=tk.Entry(w,font=("Segoe UI",11)); details.pack(fill="x",padx=24)
        def save():
            name=title.get().strip(); dt=when.get().strip()
            if not name: messagebox.showwarning("SATVEX","Enter an event title."); return
            try: datetime.strptime(dt,"%Y-%m-%d %H:%M")
            except ValueError: messagebox.showwarning("SATVEX","Use YYYY-MM-DD HH:MM."); return
            from database import get_connection
            with get_connection() as conn: conn.execute("INSERT INTO events(title,event_date,details) VALUES(?,?,?)",(name,dt,details.get().strip()))
            w.destroy(); self.show_calendar()
        self.button(w,"Save event",save).pack(pady=22)

    def show_analytics(self):
        self.clear(); self.heading("Productivity","A simple summary of your saved work.")
        tasks=get_tasks(); total=len(tasks); done=sum(1 for t in tasks if t[5]); pending=total-done
        high=sum(1 for t in tasks if t[3]=="High" and not t[5])
        stats=[("Tasks completed",done),("Tasks pending",pending),("High-priority pending",high),("Notes saved",len(get_notes())),("Reminders saved",len(get_reminders()))]
        for label,value in stats:
            row=tk.Frame(self.main,bg=CARD); row.pack(fill="x",padx=36,pady=5)
            tk.Label(row,text=label,fg=WHITE,bg=CARD,font=("Segoe UI",10)).pack(side="left",padx=14,pady=12)
            tk.Label(row,text=str(value),fg="#83a5ff",bg=CARD,font=("Segoe UI",13,"bold")).pack(side="right",padx=18)

    def show_planner(self):
        self.clear(); self.heading("Daily Planner","A practical plan based on your pending tasks.")
        today=date.today().strftime("%A, %d %B %Y")
        tk.Label(self.main,text=today,fg="#83a5ff",bg=BG,font=("Segoe UI",12,"bold")).pack(anchor="w",padx=38,pady=5)
        tasks=[t for t in get_tasks() if not t[5]]
        tasks.sort(key=lambda t:({"High":0,"Medium":1,"Low":2}.get(t[3],1),t[4] or "9999"))
        if not tasks: tk.Label(self.main,text="No pending tasks. Add tasks to build your daily plan.",fg=MUTED,bg=BG).pack(anchor="w",padx=40,pady=15); return
        # Estimate effort from title/description and assign priority-aware time blocks.
        def effort(task):
            text=(task[1]+" "+(task[2] or "")).lower()
            if any(k in text for k in ("project", "report", "prepare", "assignment", "study")): return 60
            if any(k in text for k in ("revise", "practice", "complete")): return 45
            return 30
        slots=[]; cursor=9*60
        for task in tasks[:8]:
            duration=effort(task); end=cursor+duration
            slots.append(f"{cursor//60:02d}:{cursor%60:02d} – {end//60:02d}:{end%60:02d}")
            cursor=end+15
            if cursor>=18*60: break
        for i,t in enumerate(tasks[:len(slots)]):
            row=tk.Frame(self.main,bg=CARD); row.pack(fill="x",padx=36,pady=5)
            tk.Label(row,text=slots[i],fg="#83a5ff",bg=CARD,font=("Segoe UI",10,"bold"),width=18).pack(side="left",padx=10,pady=13)
            tk.Label(row,text=f"{t[1]}  •  {t[3]} priority",fg=WHITE,bg=CARD,font=("Segoe UI",10)).pack(side="left",padx=8)
        if len(tasks)>len(slots): tk.Label(self.main,text=f"{len(tasks)-len(slots)} more tasks remain. Move them to another day.",fg=MUTED,bg=BG).pack(anchor="w",padx=40,pady=10)

    def new_chat(self):
        self.current_conversation_id=new_conversation("New chat")
        self.chat_history=[]
        self.show_ai()
        self.refresh_chat_list()

    def load_conversation(self,cid):
        self.current_conversation_id=cid
        rows=get_messages(cid)
        self.chat_history=[{"role":r[0],"content":r[1]} for r in rows]
        self.show_ai()

    def show_study_assistant(self):
        self.show_ai()
        self.ai_entry.insert(0,"Act as my study assistant. Help me understand a topic step by step, create a study plan, and give me practice questions. My topic is: ")

    def show_coding_assistant(self):
        self.show_ai()
        self.ai_entry.delete("1.0","end")
        self.ai_entry.insert(0,"Act as my programming mentor. Explain the solution clearly, write beginner-friendly code, and help debug errors. My programming question: ")
        self.ai_entry.focus_set()

    def show_data_analyst(self):
        from tkinter import filedialog
        self.clear(); self.heading("Data Analyst","Analyse local CSV and Excel files with your offline AI model.")
        tk.Label(self.main,text="Choose a CSV or XLSX file. SATVEX will extract a bounded preview and send it to your local Ollama model when you ask a question.",
            fg=MUTED,bg=BG,wraplength=760,justify="left").pack(anchor="w",padx=38,pady=8)
        state={"content":"","name":""}
        status=tk.Label(self.main,text="No dataset selected.",fg=WHITE,bg=CARD,anchor="w",padx=12,pady=12)
        status.pack(fill="x",padx=36,pady=10)
        question=tk.Entry(self.main,font=("Segoe UI",11),bg=CARD,fg=WHITE,insertbackground=WHITE,relief="flat")
        question.pack(fill="x",padx=36,pady=8,ipady=10)
        question.insert(0,"Summarize this dataset and identify useful patterns.")
        def choose():
            path=filedialog.askopenfilename(filetypes=[("Data files","*.csv *.xlsx"),("All files","*.*")])
            if not path: return
            try:
                ext=pathlib.Path(path).suffix.lower()
                if ext==".csv":
                    import csv
                    with open(path,"r",encoding="utf-8-sig",newline="") as f:
                        rows=list(csv.reader(f))[:101]
                    content="\n".join(", ".join(row) for row in rows)
                elif ext==".xlsx":
                    from openpyxl import load_workbook
                    wb=load_workbook(path,read_only=True,data_only=True)
                    ws=wb.active
                    rows=list(ws.iter_rows(values_only=True))[:101]
                    content="\n".join(", ".join("" if v is None else str(v) for v in row) for row in rows)
                    wb.close()
                else: raise ValueError("Choose a CSV or XLSX file.")
                state["content"]=content[:18000]; state["name"]=pathlib.Path(path).name
                status.configure(text=f"Loaded: {state['name']} — preview limited to the first 100 rows.")
            except Exception as exc: messagebox.showerror("Data Analyst",str(exc))
        def ask():
            if not state["content"]:
                messagebox.showinfo("Data Analyst","Choose a dataset first."); return
            prompt=("Analyse this local dataset named "+state["name"]+".\n"+state["content"]+
                    "\n\nUser's question: "+question.get()+"\nState any limitations; do not invent calculations not supported by the preview.")
            self.show_ai(); self.ai_entry.delete("1.0","end"); self.ai_entry.insert(0,prompt); self.handle_ai()
        row=tk.Frame(self.main,bg=BG); row.pack(anchor="w",padx=36,pady=8)
        self.button(row,"Choose CSV / Excel",choose).pack(side="left",padx=(0,8))
        self.button(row,"Ask SATVEX",ask).pack(side="left")
        tk.Label(self.main,text="Privacy: data is processed by your local Ollama model. Only the first 100 rows and a limited text preview are included to control memory use.",
            fg=MUTED,bg=BG,wraplength=760,justify="left").pack(anchor="w",padx=38,pady=12)

    def show_web_search(self):
        self.clear(); self.heading("Smart Search","Search the web using your default browser. Internet search requires a connection.")
        row=tk.Frame(self.main,bg=BG); row.pack(fill="x",padx=36,pady=10)
        entry=tk.Entry(row,font=("Segoe UI",12),width=55); entry.pack(side="left",ipady=9,fill="x",expand=True)
        def search():
            q=entry.get().strip()
            if q: webbrowser.open("https://www.google.com/search?q="+__import__("urllib.parse").parse.quote(q))
        self.button(row,"Search web",search).pack(side="left",padx=8)
        entry.bind("<Return>",lambda e:search())
        tk.Label(self.main,text="You can also ask SATVEX to explain or summarize information you find. Web pages are opened in your browser; SATVEX does not automatically read them in this version.",fg=MUTED,bg=BG,wraplength=750,justify="left").pack(anchor="w",padx=38,pady=12)

    def show_file_assistant(self):
        from tkinter import filedialog
        self.clear(); self.heading("File Assistant","Open a document and send its extracted text to your local AI.")
        tk.Label(self.main,text="Supported: TXT, Markdown, PDF, DOCX and CSV. Files are processed locally by Ollama.",fg=MUTED,bg=BG).pack(anchor="w",padx=38,pady=5)
        def choose():
            path=filedialog.askopenfilename(filetypes=[("Documents","*.txt *.md *.pdf *.docx *.csv"),("All files","*.*")])
            if not path: return
            try:
                ext=pathlib.Path(path).suffix.lower()
                if ext in (".txt",".md"): content=pathlib.Path(path).read_text(encoding="utf-8",errors="replace")
                elif ext==".pdf":
                    import pypdf
                    reader=pypdf.PdfReader(path); content="\\n".join(page.extract_text() or "" for page in reader.pages)
                elif ext==".docx":
                    from docx import Document
                    content="\\n".join(p.text for p in Document(path).paragraphs)
                else: raise ValueError("Unsupported file type.")
                self.show_ai()
                self.ai_entry.insert(0,"Please summarize and explain this document.\\n\\n"+content[:14000])
                messagebox.showinfo("File loaded","Document text loaded into AI chat. Press Send to analyze it.")
            except ImportError as exc:
                messagebox.showerror("Optional package missing",f"Install the required package in SATVEX's environment.\\nDetails: {exc}")
            except Exception as exc: messagebox.showerror("File Assistant",str(exc))
        self.button(self.main,"Choose a document",choose).pack(anchor="w",padx=38,pady=18)
        tk.Label(self.main,text="For privacy, the selected document is processed by the local Ollama model when you send it. Avoid sending sensitive files unless you are comfortable with the content being processed by your local model.",fg=MUTED,bg=BG,wraplength=760,justify="left").pack(anchor="w",padx=38)

    def show_ai(self):
        if self.current_conversation_id is None:
            self.current_conversation_id=new_conversation("New chat")
        self.clear()
        # ChatGPT-inspired, native Tk interface: persistent header, scrollable message feed,
        # centered welcome state and a multiline composer.
        header=tk.Frame(self.main,bg=BG)
        header.pack(fill="x",padx=34,pady=(20,10))
        titlebox=tk.Frame(header,bg=BG); titlebox.pack(side="left")
        tk.Label(titlebox,text="SATVEX",font=("Segoe UI",21,"bold"),fg=WHITE,bg=BG).pack(anchor="w")
        tk.Label(titlebox,text="Your private AI workspace · Local-first",font=("Segoe UI",9),fg=MUTED,bg=BG).pack(anchor="w",pady=(1,0))
        self.button(header,"Export",self.export_current_chat,"#252d3a").pack(side="right",padx=(6,0))
        self.button(header,"New chat",self.new_chat,BLUE).pack(side="right")

        shell=tk.Frame(self.main,bg=BG)
        shell.pack(fill="both",expand=True,padx=24,pady=(4,0))
        self.chat_canvas=tk.Canvas(shell,bg=BG,highlightthickness=0,borderwidth=0)
        scroll=ttk.Scrollbar(shell,orient="vertical",command=self.chat_canvas.yview)
        self.chat_canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y")
        self.chat_canvas.pack(side="left",fill="both",expand=True)
        self.chat_feed=tk.Frame(self.chat_canvas,bg=BG)
        self.chat_window=self.chat_canvas.create_window((0,0),window=self.chat_feed,anchor="nw")
        self.chat_feed.bind("<Configure>",lambda e:self.chat_canvas.configure(scrollregion=self.chat_canvas.bbox("all")))
        self.chat_canvas.bind("<Configure>",lambda e:self.chat_canvas.itemconfigure(self.chat_window,width=e.width))
        self.chat_canvas.bind_all("<MouseWheel>",self._chat_mousewheel)
        self.chat_canvas.bind_all("<Button-4>",lambda e:self.chat_canvas.yview_scroll(-3,"units"))
        self.chat_canvas.bind_all("<Button-5>",lambda e:self.chat_canvas.yview_scroll(3,"units"))

        composer_outer=tk.Frame(self.main,bg=BG)
        composer_outer.pack(fill="x",padx=34,pady=(12,8))
        composer=tk.Frame(composer_outer,bg=CARD,highlightthickness=1,highlightbackground="#30394a")
        composer.pack(fill="x")
        self.ai_entry=tk.Text(composer,height=2,font=("Segoe UI",11),bg=CARD,fg=WHITE,
            insertbackground=WHITE,relief="flat",wrap="word",bd=0,padx=14,pady=12)
        self.ai_entry.pack(side="left",fill="both",expand=True)
        self.ai_entry.bind("<Return>",self._composer_enter)
        self.ai_entry.bind("<Shift-Return>",lambda e:None)
        controls=tk.Frame(composer,bg=CARD); controls.pack(side="right",anchor="s",padx=8,pady=7)
        self.voice_button=self.button(controls,"Voice",self.toggle_voice,"#303746"); self.voice_button.pack(side="left",padx=3)
        self.button(controls,"Mic",self.start_listening,"#176b60").pack(side="left",padx=3)
        self.send_button=self.button(controls,"Send ↑",self.handle_ai,BLUE); self.send_button.pack(side="left",padx=3)
        tk.Label(composer_outer,text="SATVEX can make mistakes. Check important information.",font=("Segoe UI",8),fg="#707b8c",bg=BG).pack(pady=(6,0))

        rows=get_messages(self.current_conversation_id)
        if rows:
            for role,content in rows:
                self.chat_add("You" if role=="user" else "SATVEX",content)
        else:
            welcome=tk.Frame(self.chat_feed,bg=BG)
            welcome.pack(fill="x",pady=(70,26))
            tk.Label(welcome,text="What would you like to work on?",font=("Segoe UI",22,"bold"),fg=WHITE,bg=BG).pack()
            tk.Label(welcome,text="Ask a question, plan your day, understand a document, or work through an idea.",font=("Segoe UI",10),fg=MUTED,bg=BG).pack(pady=(8,18))
            chips=tk.Frame(welcome,bg=BG); chips.pack()
            for label,prompt in [("Plan my day","Help me plan my day"),("Study something","Explain a topic step by step"),("Manage tasks","Show my tasks"),("Write or improve","Help me improve a piece of writing")]:
                b=tk.Button(chips,text=label,command=lambda x=prompt:self._insert_prompt(x),font=("Segoe UI",9),fg="#dce5f5",bg="#1c2533",activebackground="#2b3a50",relief="flat",bd=0,padx=13,pady=9,cursor="hand2")
                b.pack(side="left",padx=4,pady=4)
        self.root.after(80,self._scroll_chat_bottom)
        self.ai_entry.focus_set()

    def _chat_mousewheel(self,event):
        if hasattr(self,"chat_canvas") and self.chat_canvas.winfo_exists():
            self.chat_canvas.yview_scroll(int(-1*(event.delta/120)),"units")

    def _scroll_chat_bottom(self):
        try: self.chat_canvas.update_idletasks(); self.chat_canvas.yview_moveto(1.0)
        except tk.TclError: pass

    def _composer_enter(self,event):
        if event.state & 0x0001: return None
        self.handle_ai(); return "break"

    def _insert_prompt(self,prompt):
        self.ai_entry.delete("1.0","end"); self.ai_entry.insert("1.0",prompt); self.ai_entry.focus_set()

    def chat_add(self,who,text):
        if not hasattr(self,"chat_feed") or not self.chat_feed.winfo_exists(): return
        row=tk.Frame(self.chat_feed,bg=BG)
        row.pack(fill="x",padx=22,pady=10)
        is_user=(who=="You")
        side="e" if is_user else "w"
        bubble_bg="#243b61" if is_user else "#171e29"
        wrap=max(360,min(720,self.chat_canvas.winfo_width()-180))
        bubble=tk.Frame(row,bg=bubble_bg,highlightthickness=1,highlightbackground="#34445d" if is_user else "#293241")
        bubble.pack(anchor=side)
        label=tk.Label(bubble,text="YOU" if is_user else "SATVEX",font=("Segoe UI",8,"bold"),fg="#a9c8ff" if is_user else "#79d9b0",bg=bubble_bg)
        label.pack(anchor="w",padx=14,pady=(10,3))
        body=tk.Label(bubble,text=str(text),font=("Segoe UI",10),fg=WHITE,bg=bubble_bg,wraplength=wrap,justify="left",anchor="w")
        body.pack(anchor="w",fill="x",padx=14,pady=(0,11))
        if not is_user:
            self.stream_label=body
        self.root.after(30,self._scroll_chat_bottom)

    def search_conversations(self):
        from tkinter import simpledialog
        query=simpledialog.askstring("Search conversations","Search chat titles and messages:",parent=self.root)
        if not query or not query.strip(): return
        q=query.strip().lower(); matches=[]
        for cid,title,created,updated in list_conversations(500):
            if q in title.lower() or any(q in content.lower() for role,content in get_messages(cid)):
                matches.append((cid,title))
        win=tk.Toplevel(self.root); win.title("Conversation search"); win.geometry("460x420"); win.configure(bg=SIDE)
        tk.Label(win,text=f"Results for: {query}",fg=WHITE,bg=SIDE,font=("Segoe UI",12,"bold")).pack(anchor="w",padx=15,pady=12)
        area=tk.Frame(win,bg=SIDE); area.pack(fill="both",expand=True,padx=10,pady=5)
        if not matches: tk.Label(area,text="No matching conversations.",fg=MUTED,bg=SIDE).pack(anchor="w",padx=8)
        for cid,title in matches:
            tk.Button(area,text=title,anchor="w",command=lambda x=cid:(win.destroy(),self.load_conversation(x)),
                fg=WHITE,bg=CARD,activebackground="#303746",relief="flat",padx=10,pady=8).pack(fill="x",pady=3)

    def export_current_chat(self):
        from tkinter import filedialog
        if self.current_conversation_id is None: return
        rows=get_messages(self.current_conversation_id)
        if not rows:
            messagebox.showinfo("Export chat","This conversation is empty."); return
        path=filedialog.asksaveasfilename(defaultextension=".txt",initialfile="satvex_conversation.txt",
            filetypes=[("Text file","*.txt"), ("Markdown","*.md")])
        if not path: return
        try:
            title=next((r[1] for r in list_conversations(500) if r[0]==self.current_conversation_id),"SATVEX conversation")
            with open(path,"w",encoding="utf-8") as f:
                f.write(title+"\n"+"="*len(title)+"\n\n")
                for role,content in rows:
                    f.write(("You" if role=="user" else "SATVEX")+"\n"+content+"\n\n")
            messagebox.showinfo("Export chat","Conversation exported successfully.")
        except Exception as exc: messagebox.showerror("Export chat",str(exc))

    def handle_ai(self):
        msg=self.ai_entry.get("1.0","end").strip()
        if not msg or self.ai_busy: return
        self.ai_entry.delete("1.0","end")
        self.chat_add("You",msg)
        if self.current_conversation_id is None:
            self.current_conversation_id=new_conversation(msg[:38] or "New chat")
        messages=get_messages(self.current_conversation_id)
        if len(messages)==0:
            rename_conversation(self.current_conversation_id,msg[:38] or "New chat")
        add_message(self.current_conversation_id,"user",msg)
        self.refresh_chat_list()
        self.ai_busy=True
        self.send_button.configure(state="disabled",text="Thinking…")
        self.chat_add("SATVEX","")
        self._last_user_message=msg
        history=list(self.chat_history)
        worker=threading.Thread(target=self._ai_worker,args=(msg,history),daemon=True)
        worker.start()
        self._poll_ai_queue()

    def _ai_worker(self,msg,history):
        try:
            cmd=understand_command(msg)
            action=cmd.get("action","CHAT")
            title=(cmd.get("title") or "").strip()
            low=msg.lower().strip()
            if low.startswith(("remember that ", "remember ")):
                content=msg.split(" ",1)[1].strip()
                save_memory(content)
                self.ai_queue.put(("done", "I'll remember that for future SATVEX sessions.", None))
            elif low in ("what do you remember?", "show my memory", "show memories"):
                rows=get_memories(); answer="\n".join("• "+r[1] for r in rows) or "I haven't saved any memories yet. Say 'Remember that ...' to save one."
                self.ai_queue.put(("done",answer,None))
            elif action=="ADD_TASK":
                add_task(title or msg,cmd.get("description",""),cmd.get("priority","Medium"))
                answer=f"Task added: {title or msg}"
                self.ai_queue.put(("done",answer,None))
            elif action=="GET_TASKS":
                rows=get_tasks(); answer="\n".join(f"{t[1]} — {'Completed' if t[5] else 'Pending'}" for t in rows) or "No tasks saved."
                self.ai_queue.put(("done",answer,None))
            elif action in ("COMPLETE_TASK","DELETE_TASK"):
                item=find_task_by_title(title)
                if not item: answer=f"I couldn't find a task matching '{title}'."
                else:
                    complete_task(item[0]) if action=="COMPLETE_TASK" else delete_task(item[0])
                    answer=("Completed: " if action=="COMPLETE_TASK" else "Deleted: ")+item[1]
                self.ai_queue.put(("done",answer,None))
            elif action=="ADD_NOTE":
                add_note(cmd.get("title") or "Quick note",cmd.get("content") or msg)
                self.ai_queue.put(("done","Your note has been saved.",None))
            elif action=="GET_NOTES":
                rows=get_notes(); answer="\n\n".join(f"{n[1]}: {n[2]}" for n in rows) or "No notes saved."
                self.ai_queue.put(("done",answer,None))
            elif action in ("FIND_NOTE","DELETE_NOTE"):
                item=find_note_by_title(title)
                if not item: answer=f"No note found for '{title}'."
                elif action=="FIND_NOTE": answer=f"{item[1]}\n{item[2]}"
                else: delete_note(item[0]); answer=f"Deleted note: {item[1]}"
                self.ai_queue.put(("done",answer,None))
            elif action=="ADD_REMINDER":
                when=cmd.get("reminder_time","")
                datetime.strptime(when,"%Y-%m-%d %H:%M")
                add_reminder(title,when)
                self.ai_queue.put(("done",f"Reminder saved: {title} at {when}",None))
            elif action=="GET_REMINDERS":
                rows=get_reminders(); answer="\n".join(f"{r[1]} — {r[2]} — {'Completed' if r[3] else 'Pending'}" for r in rows) or "No reminders saved."
                self.ai_queue.put(("done",answer,None))
            elif action in ("COMPLETE_REMINDER","DELETE_REMINDER"):
                item=find_reminder_by_title(title)
                if not item: answer=f"No reminder found for '{title}'."
                else:
                    complete_reminder(item[0]) if action=="COMPLETE_REMINDER" else delete_reminder(item[0])
                    answer=("Completed: " if action=="COMPLETE_REMINDER" else "Deleted: ")+item[1]
                self.ai_queue.put(("done",answer,None))
            else:
                pieces=[]
                context=self._workspace_context()
                for chunk in stream_ai(msg,history,context):
                    pieces.append(chunk)
                    self.ai_queue.put(("chunk",chunk,None))
                self.ai_queue.put(("done","".join(pieces),"chat"))
        except Exception as exc:
            self.ai_queue.put(("done",f"I ran into a problem: {exc}\n\nCheck that Ollama is running and the Llama 3.2 model is installed. Your saved tasks and notes are not affected.",None))

    def _poll_ai_queue(self):
        chat_available=self.winfo_chat_available()
        finished=False
        try:
            while True:
                kind,text,extra=self.ai_queue.get_nowait()
                if kind=="chunk":
                    if chat_available and hasattr(self,"stream_label") and self.stream_label.winfo_exists():
                        current=self.stream_label.cget("text")
                        self.stream_label.configure(text=current+text)
                        self.root.after(20,self._scroll_chat_bottom)
                elif kind=="done":
                    if text and self.current_conversation_id is not None:
                        add_message(self.current_conversation_id,"assistant",text)
                        self.refresh_chat_list()
                    if text and extra!="chat" and chat_available:
                        # Non-streamed tool result: fill the assistant bubble created at send time.
                        if hasattr(self,"stream_label") and self.stream_label.winfo_exists():
                            self.stream_label.configure(text=text)
                    if chat_available: self.root.after(20,self._scroll_chat_bottom)
                    if extra=="chat":
                        # Keep a short rolling conversation for follow-up questions.
                        # The assistant response is the text already streamed above.
                        self.chat_history.append({"role":"user","content":self._last_user_message})
                        self.chat_history.append({"role":"assistant","content":text})
                        self.chat_history=self.chat_history[-12:]
                    if self.voice_enabled and text:
                        threading.Thread(target=self._speak, args=(text,), daemon=True).start()
                    self.ai_busy=False
                    try:
                        if hasattr(self,"send_button") and self.send_button.winfo_exists():
                            self.send_button.configure(state="normal",text="Send")
                    except tk.TclError:
                        pass
                    finished=True
        except queue.Empty:
            pass
        if not finished and self.ai_busy:
            self.root.after(40,self._poll_ai_queue)

    def _workspace_context(self):
        """Build a compact, current snapshot so chat can answer using saved work."""
        try:
            tasks=get_tasks(); notes=get_notes(); reminders=get_reminders(); memories=get_memories()
            lines=["Saved memories:"]+["- "+m[1] for m in memories[:12]]
            lines += ["Pending tasks:"]+[f"- {t[1]} ({t[3]} priority; due {t[4] or 'not set'})" for t in tasks if not t[5]][:12]
            lines += ["Recent notes:"]+[f"- {n[1]}: {n[2][:220]}" for n in notes[:6]]
            lines += ["Upcoming reminders:"]+[f"- {r[1]} at {r[2]}" for r in reminders if not r[3]][:8]
            return "\n".join(lines)
        except Exception:
            return ""

    def show_memory(self):
        self.clear(); self.heading("Memory", "Facts you explicitly ask SATVEX to remember are saved locally on this computer.")
        info=tk.Frame(self.main,bg=CARD); info.pack(fill="x",padx=36,pady=8)
        tk.Label(info,text="Use AI chat: Remember that I prefer Python examples.\nAsk: What do you remember?",fg=WHITE,bg=CARD,justify="left",font=("Segoe UI",10)).pack(anchor="w",padx=15,pady=12)
        rows=get_memories()
        if not rows: tk.Label(self.main,text="No saved memories yet.",fg=MUTED,bg=BG).pack(anchor="w",padx=40,pady=12)
        for row in rows:
            box=tk.Frame(self.main,bg=CARD); box.pack(fill="x",padx=36,pady=4)
            tk.Label(box,text=row[1],fg=WHITE,bg=CARD,wraplength=650,justify="left").pack(side="left",fill="x",expand=True,padx=12,pady=10)
            self.button(box,"Delete",lambda mid=row[0]:(delete_memory(mid),self.show_memory()),RED).pack(side="right",padx=8)

    def toggle_voice(self):
        self.voice_enabled=not self.voice_enabled
        if hasattr(self,"voice_button") and self.voice_button.winfo_exists():
            self.voice_button.configure(text="Speak replies: ON" if self.voice_enabled else "Speak replies: OFF")

    def _speak(self,text):
        try:
            import pyttsx3
            engine=pyttsx3.init(); engine.say(text[:1200]); engine.runAndWait(); engine.stop()
        except Exception as exc:
            self.ai_queue.put(("done", f"Voice output unavailable: {exc}", None))


    def start_listening(self):
        """Speech-to-text using the Windows microphone and Google's online service."""
        if self.ai_busy:
            messagebox.showinfo("SATVEX", "Wait for the current AI response to finish.")
            return
        try:
            import speech_recognition as sr
            sr.Microphone.list_microphone_names()
        except (ImportError, OSError) as exc:
            messagebox.showerror(
                "Voice input unavailable",
                "SATVEX could not load microphone support.\n\n"
                "Install SpeechRecognition and PyAudio in SATVEX's environment.\n"
                f"Details: {exc}"
            )
            return

        # Do not tell the user to speak until calibration has finished.
        self.chat_add("SATVEX", "Preparing microphone… please stay quiet for 2 seconds.")

        def listen():
            try:
                import speech_recognition as sr
                recognizer = sr.Recognizer()
                recognizer.energy_threshold = 300
                recognizer.dynamic_energy_threshold = True
                recognizer.pause_threshold = 1.0

                # This is the device that was verified by the user's microphone test.
                microphone = sr.Microphone(device_index=1)
                with microphone as source:
                    recognizer.adjust_for_ambient_noise(source, duration=2.0)
                    self.root.after(0, lambda: self.chat_add(
                        "SATVEX", "Calibration complete. Now speak clearly…"
                    ))
                    audio = recognizer.listen(
                        source, timeout=8, phrase_time_limit=10
                    )

                phrase = recognizer.recognize_google(audio)
                self.root.after(0, lambda text=phrase: self._put_recognized_text(text))
            except sr.WaitTimeoutError:
                error_text = "No speech detected. Click Mic, wait for calibration to finish, then speak."
                self.root.after(0, lambda err=error_text: messagebox.showinfo("Voice input", err))
            except sr.UnknownValueError:
                error_text = "Google received the recording but could not understand it. Try a short, clear sentence after the calibration message."
                self.root.after(0, lambda err=error_text: messagebox.showinfo("Voice input", err))
            except sr.RequestError as exc:
                error_text = f"Google speech recognition service/network error: {exc}. Check your internet connection."
                self.root.after(0, lambda err=error_text: messagebox.showerror("Voice input", err))
            except Exception as exc:
                error_text = f"{type(exc).__name__}: {exc}"
                self.root.after(0, lambda err=error_text: messagebox.showerror("Voice input", f"Microphone error: {err}"))

        threading.Thread(target=listen, daemon=True).start()

    def _put_recognized_text(self,phrase):
        if hasattr(self,"ai_entry") and self.ai_entry.winfo_exists():
            self.ai_entry.delete("1.0","end")
            self.ai_entry.insert(0,phrase)
            self.handle_ai()

    def show_system_control(self):
        """Open a small allow-listed set of common desktop apps and websites."""
        self.clear(); self.heading("Quick Controls", "Open common tools and websites from SATVEX. Only predefined actions are available.")
        box=tk.Frame(self.main,bg=CARD); box.pack(fill="x",padx=36,pady=10)
        tk.Label(box,text="Desktop applications",font=("Segoe UI",14,"bold"),fg=WHITE,bg=CARD).pack(anchor="w",padx=16,pady=(14,8))
        row=tk.Frame(box,bg=CARD); row.pack(anchor="w",padx=16,pady=(0,14))
        def open_app(name):
            try:
                if sys.platform == "win32":
                    commands={"Calculator":["calc.exe"],"Notepad":["notepad.exe"],"Paint":["mspaint.exe"]}
                    subprocess.Popen(commands[name])
                elif sys.platform == "darwin":
                    commands={"Calculator":["open","-a","Calculator"],"Notepad":["open","-a","TextEdit"],"Paint":["open","-a","Preview"]}
                    subprocess.Popen(commands[name])
                else:
                    commands={"Calculator":["gnome-calculator"],"Notepad":["gedit"],"Paint":[" pinta ".strip()]}
                    subprocess.Popen(commands[name])
            except Exception as exc:
                messagebox.showerror("SATVEX Quick Controls", f"Could not open {name}. It may not be installed.\n\n{exc}")
        for name in ("Calculator", "Notepad", "Paint"):
            self.button(row, f"Open {name}", lambda n=name: open_app(n)).pack(side="left",padx=(0,8))
        tk.Label(box,text="Websites",font=("Segoe UI",14,"bold"),fg=WHITE,bg=CARD).pack(anchor="w",padx=16,pady=(4,8))
        row2=tk.Frame(box,bg=CARD); row2.pack(anchor="w",padx=16,pady=(0,14))
        for label,url in (("Google","https://www.google.com"),("YouTube","https://www.youtube.com"),("GitHub","https://github.com")):
            self.button(row2,f"Open {label}",lambda u=url:webbrowser.open(u),"#586174").pack(side="left",padx=(0,8))
        tk.Label(box,text="Safety: SATVEX only opens the applications and websites shown here. It does not run arbitrary terminal commands or control files without your confirmation.",fg=MUTED,bg=CARD,wraplength=720,justify="left").pack(anchor="w",padx=16,pady=(0,16))

    def show_settings(self):
        self.clear()
        self.heading("Settings","Make SATVEX work the way you do.")
        box=tk.Frame(self.main,bg=CARD); box.pack(fill="x",padx=36,pady=8)
        tk.Label(box,text="Voice features",fg=WHITE,bg=CARD,font=("Segoe UI",14,"bold")).pack(anchor="w",padx=16,pady=(14,5))
        tk.Label(box,text="Speak replies: use the Voice button in AI Assistant.\nVoice input: click Speak beside the chat box. Speech transcription currently uses Google's online service when you choose the microphone button; your audio is sent for transcription. AI answers run locally through Ollama.",fg=MUTED,bg=CARD,justify="left",wraplength=700).pack(anchor="w",padx=16,pady=6)
        tk.Label(box,text="AI engine",fg=WHITE,bg=CARD,font=("Segoe UI",14,"bold")).pack(anchor="w",padx=16,pady=(18,5))
        tk.Label(box,text="SATVEX uses Ollama with the llama3.2 model. AI chat runs locally on your computer; voice transcription uses an online Google service when you choose the microphone button.",fg=MUTED,bg=CARD,justify="left",wraplength=700).pack(anchor="w",padx=16,pady=6)
        tk.Label(box,text="Windows startup",fg=WHITE,bg=CARD,font=("Segoe UI",14,"bold")).pack(anchor="w",padx=16,pady=(18,5))
        tk.Label(box,text="Create or remove a startup launcher for this SATVEX folder.",fg=MUTED,bg=CARD).pack(anchor="w",padx=16)
        row=tk.Frame(box,bg=CARD); row.pack(anchor="w",padx=16,pady=12)
        self.button(row,"Enable launch at Windows startup",self.enable_startup,GREEN).pack(side="left",padx=(0,8))
        self.button(row,"Disable startup launch",self.disable_startup,RED).pack(side="left")
        tk.Label(box,text="Data & backup",fg=WHITE,bg=CARD,font=("Segoe UI",14,"bold")).pack(anchor="w",padx=16,pady=(12,5))
        tk.Label(box,text=f"Database location: {__import__('database').DATABASE_PATH}\nBack up the data folder regularly. Never replace it when installing an update.",fg=MUTED,bg=CARD,justify="left",wraplength=700).pack(anchor="w",padx=16,pady=(0,16))

        self.button(box,"Create database backup",self.create_database_backup,"#586174").pack(anchor="w",padx=16,pady=(0,16))

    def create_database_backup(self):
        import shutil
        from tkinter import filedialog
        from database import DATABASE_PATH
        target=filedialog.asksaveasfilename(defaultextension=".db",initialfile="satvex_backup.db",
            filetypes=[("SQLite database","*.db")])
        if not target: return
        try:
            shutil.copy2(DATABASE_PATH,target)
            messagebox.showinfo("SATVEX Backup",f"Backup created successfully:\\n{target}")
        except Exception as exc: messagebox.showerror("Backup failed",str(exc))

    def _startup_file(self):
        import os
        return pathlib.Path(os.environ.get("APPDATA",str(pathlib.Path.home()))) / "Microsoft/Windows/Start Menu/Programs/Startup/SATVEX.bat"

    def enable_startup(self):
        launcher=self._startup_file()
        launcher.parent.mkdir(parents=True,exist_ok=True)
        launcher.write_text('@echo off\ncd /d "'+str(pathlib.Path(__file__).resolve().parent)+'"\nstart "" "'+sys.executable+'" "'+str(pathlib.Path(__file__).resolve())+'"\n',encoding="utf-8")
        messagebox.showinfo("SATVEX","Startup launch enabled. SATVEX will open when you sign in to Windows.")

    def disable_startup(self):
        launcher=self._startup_file()
        if launcher.exists():
            launcher.unlink()
            messagebox.showinfo("SATVEX","Startup launch disabled.")
        else:
            messagebox.showinfo("SATVEX","Startup launch was not enabled.")

    def winfo_chat_available(self):
        try:
            return hasattr(self,"chat_feed") and self.chat_feed.winfo_exists()
        except tk.TclError:
            return False

if __name__=="__main__":
    root=tk.Tk()
    app=SatvexApp(root)
    root.mainloop()
