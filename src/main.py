"""Cerca file ricorsivamente e permette di eliminarli da una GUI Tkinter.

Per usare l'opzione (consigliata) "Sposta nel Cestino":
    python -m pip install Send2Trash

L'eliminazione definitiva non richiede librerie esterne.
"""
from os import path, walk
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from tkinter import filedialog, messagebox, simpledialog, ttk, Label, Button, Checkbutton, BooleanVar, StringVar, \
	Toplevel, Scrollbar, Entry, Tk
from typing import Final

try:
	from send2trash import send2trash
except ImportError:
	send2trash = None

CHECKED: Final[str] = "☑"
UNCHECKED: Final[str] = "☐"


def trova_file(cartella: Path):
	"""Ritorna (percorsi_relativi, errori), senza seguire link o junction."""
	trovati = []
	errori = []

	def registra_errore(err):
		errori.append(str(err))

	for corrente, sottocartelle, nomi in walk(
			cartella, onerror=registra_errore
	):
		for nome in nomi:
			if nome.casefold().endswith('.mp3'):
				continue
			assoluto = Path(corrente) / nome
			trovati.append(str(assoluto.relative_to(cartella)))

	trovati.sort(key=str.casefold)
	return trovati, errori


def interno_alla_cartella(percorso: Path, cartella: Path) -> bool:
	"""Verifica che la destinazione reale sia contenuta nella cartella cercata."""
	try:
		return path.normcase(path.commonpath((str(cartella), str(percorso.resolve())))) == path.normcase(str(cartella))
	except (OSError, ValueError):
		return False


class FinestraRisultati(Toplevel):
	def __init__(self, master, cartella: Path):
		super().__init__(master)
		self.cartella = cartella
		self.title("Selezione dei file da eliminare")
		self.geometry("900x590")
		self.minsize(630, 400)
		self.transient(master)

		self.risultati = []
		self.selezionati = set()
		self.coda = Queue()
		self.eliminazione_definitiva = BooleanVar(value=False)
		self.stato = StringVar(value="Ricerca in corso...")

		contenitore = ttk.Frame(self, padding=12)
		contenitore.pack(fill="both", expand=True)
		Label(contenitore, text="Cartella di partenza:").pack(anchor="w")
		Label(contenitore, text=str(cartella), wraplength=850).pack(anchor="w", pady=(0, 9))

		elenco = ttk.Frame(contenitore)
		elenco.pack(fill="both", expand=True)
		self.tabella = ttk.Treeview(
			elenco, columns=("selezione", "percorso"), show="headings", selectmode="browse"
		)
		self.tabella.heading("selezione", text="✓")
		self.tabella.heading("percorso", text="Percorso relativo")
		self.tabella.column("selezione", width=53, minwidth=53, stretch=False, anchor="center")
		self.tabella.column("percorso", width=735, anchor="w")
		barra_verticale = Scrollbar(elenco, command=self.tabella.yview)
		barra_orizzontale = Scrollbar(elenco, orient="horizontal", command=self.tabella.xview)
		self.tabella.configure(yscrollcommand=barra_verticale.set, xscrollcommand=barra_orizzontale.set)
		self.tabella.grid(row=0, column=0, sticky="nsew")
		barra_verticale.grid(row=0, column=1, sticky="ns")
		barra_orizzontale.grid(row=1, column=0, sticky="ew")
		elenco.rowconfigure(0, weight=1)
		elenco.columnconfigure(0, weight=1)

		self.tabella.bind("<ButtonRelease-1>", self.clic_su_riga)
		self.tabella.bind("<space>", self.spazio_su_riga)
		Label(contenitore, textvariable=self.stato).pack(anchor="w", pady=(10, 7))

		comandi = ttk.Frame(contenitore)
		comandi.pack(fill="x")
		self.tutti = Button(comandi, text="Seleziona tutti", command=lambda: self.imposta_tutti(True))
		self.nessuno = Button(comandi, text="Deseleziona tutti", command=lambda: self.imposta_tutti(False))
		self.inverti = Button(comandi, text="Inverti selezione", command=self.inverti_selezione)
		self.tutti.pack(side="left", padx=(0, 6))
		self.nessuno.pack(side="left", padx=(0, 6))
		self.inverti.pack(side="left")

		Checkbutton(
			contenitore,
			text="Eliminazione definitiva (non spostare nel Cestino)",
			variable=self.eliminazione_definitiva,
		).pack(anchor="w", pady=(12, 7))

		azioni = ttk.Frame(contenitore)
		azioni.pack(fill="x")
		self.elimina = Button(azioni, text="Elimina file selezionati", command=self.elimina_selezionati)
		self.elimina.pack(side="left")
		Button(azioni, text="Chiudi", command=self.destroy).pack(side="right")
		self.abilita_comandi(False)

		Thread(target=self._ricerca_in_thread, daemon=True).start()
		self.after(100, self.controlla_ricerca)

	def abilita_comandi(self, abilitati: bool):
		stato = "normal" if abilitati else "disabled"
		for bottone in (self.tutti, self.nessuno, self.inverti):
			bottone.configure(state=stato)
		self.elimina.configure(state="normal" if abilitati and self.selezionati else "disabled")

	def _ricerca_in_thread(self):
		try:
			self.coda.put(("ok", trova_file(self.cartella)))
		except Exception as exc:
			self.coda.put(("errore", str(exc)))

	def controlla_ricerca(self):
		try:
			tipo, risultato = self.coda.get_nowait()
		except Empty:
			self.after(100, self.controlla_ricerca)
			return
		if tipo == "errore":
			self.stato.set("Ricerca non riuscita.")
			messagebox.showerror("Errore", risultato, parent=self)
			return

		self.risultati, errori = risultato
		self.selezionati = set(str(i) for i in range(len(self.risultati)))
		self.stato.set(f"Trovati {len(self.risultati)} file. Caricamento elenco...")
		self.aggiungi_righe(0, errori)

	def aggiungi_righe(self, inizio, errori):
		fine = min(inizio + 300, len(self.risultati))
		for indice in range(inizio, fine):
			self.tabella.insert("", "end", iid=str(indice), values=(CHECKED, self.risultati[indice]))
		if fine < len(self.risultati):
			self.after(1, lambda: self.aggiungi_righe(fine, errori))
		else:
			self.aggiorna_stato()
			self.abilita_comandi(True)
			if errori:
				messagebox.showwarning(
					"Ricerca parziale",
					f"Non è stato possibile leggere {len(errori)} cartelle.\n\n"
					+ "\n".join(errori[:5]),
					parent=self,
				)

	def aggiorna_stato(self):
		quanti = len(self.tabella.get_children())
		self.stato.set(f"File nell'elenco: {quanti}  |  Selezionati: {len(self.selezionati)}")
		self.elimina.configure(state="normal" if self.selezionati else "disabled")

	def alterna(self, iid):
		if not self.tabella.exists(iid):
			return
		if iid in self.selezionati:
			self.selezionati.remove(iid)
			segno = UNCHECKED
		else:
			self.selezionati.add(iid)
			segno = CHECKED
		self.tabella.set(iid, "selezione", segno)
		self.aggiorna_stato()

	def clic_su_riga(self, evento):
		if self.tabella.identify_region(evento.x, evento.y) == "cell":
			iid = self.tabella.identify_row(evento.y)
			if iid:
				self.alterna(iid)

	def spazio_su_riga(self, _evento):
		iid = self.tabella.focus()
		if iid:
			self.alterna(iid)
		return "break"

	def imposta_tutti(self, seleziona):
		iids = self.tabella.get_children()
		self.selezionati = set(iids) if seleziona else set()
		segno = CHECKED if seleziona else UNCHECKED
		for iid in iids:
			self.tabella.set(iid, "selezione", segno)
		self.aggiorna_stato()

	def inverti_selezione(self):
		for iid in self.tabella.get_children():
			if iid in self.selezionati:
				self.selezionati.remove(iid)
				self.tabella.set(iid, "selezione", UNCHECKED)
			else:
				self.selezionati.add(iid)
				self.tabella.set(iid, "selezione", CHECKED)
		self.aggiorna_stato()

	def elimina_selezionati(self):
		iids = sorted(self.selezionati, key=int)
		if not iids:
			return

		definitivo = self.eliminazione_definitiva.get()
		if not definitivo and send2trash is None:
			messagebox.showerror(
				"Dipendenza mancante",
				"Per spostare i file nel Cestino, installa Send2Trash con:\n"
				"python -m pip install Send2Trash\n\n"
				"In alternativa puoi selezionare l'eliminazione definitiva.",
				parent=self,
			)
			return

		destinazione = "ELIMINATI DEFINITIVAMENTE" if definitivo else "spostati nel Cestino"
		conferma = messagebox.askyesno(
			"Conferma cancellazione",
			f"Stai per cancellare {len(iids)} file dalla cartella:\n\n{self.cartella}\n\n"
			f"I file saranno {destinazione}.\n\nVuoi procedere?",
			icon="warning",
			parent=self,
		)
		if not conferma:
			return
		if definitivo:
			testo = simpledialog.askstring(
				"Ultima conferma",
				"Questa operazione non è annullabile. Scrivi ELIMINA per procedere:",
				parent=self,
			)
			if testo != "ELIMINA":
				return

		riusciti = 0
		errori = []
		for iid in iids:
			relativo = self.risultati[int(iid)]
			file = self.cartella / relativo
			try:
				if file.is_symlink() or not file.is_file() or not interno_alla_cartella(file, self.cartella):
					raise OSError("Il file non esiste più o il percorso non è sicuro")
				if definitivo:
					file.unlink()
				else:
					send2trash(str(file))
			except Exception as exc:
				errori.append(f"{relativo}: {exc}")
			else:
				riusciti += 1
				self.selezionati.discard(iid)
				self.tabella.delete(iid)

		self.aggiorna_stato()
		messaggio = f"File cancellati: {riusciti}.\nErrori: {len(errori)}."
		if errori:
			messagebox.showwarning("Operazione completata con errori", messaggio + "\n\n" + "\n".join(errori[:10]),
								   parent=self)
		else:
			messagebox.showinfo("Operazione completata", messaggio, parent=self)


class Applicazione(Tk):
	def __init__(self):
		super().__init__()
		self.title("Ricerca ed eliminazione file")
		self.geometry("790x160")
		self.minsize(550, 160)
		self.percorso = StringVar()
		self.finestra_risultati = None

		pannello = ttk.Frame(self, padding=15)
		pannello.pack(fill="both", expand=True)
		Label(pannello, text="Cartella da esaminare (comprese le sottocartelle):").pack(anchor="w")
		riga = ttk.Frame(pannello)
		riga.pack(fill="x", pady=(8, 14))
		casella = Entry(riga, textvariable=self.percorso)
		casella.pack(side="left", fill="x", expand=True, padx=(0, 8))
		casella.bind("<Return>", lambda _evento: self.cerca())
		Button(riga, text="Sfoglia...", command=self.sfoglia).pack(side="left")
		Button(pannello, text="Cerca", command=self.cerca).pack(anchor="e")
		casella.focus_set()

	def sfoglia(self):
		scelta = filedialog.askdirectory(parent=self, title="Seleziona cartella")
		if scelta:
			self.percorso.set(scelta)

	def cerca(self):
		valore = self.percorso.get().strip().strip('"')
		if not valore:
			messagebox.showwarning("Percorso mancante", "Inserisci o seleziona una cartella.", parent=self)
			return
		cartella = Path(path.expandvars(path.expanduser(valore))).resolve()
		if not cartella.is_dir():
			messagebox.showerror("Percorso non valido", "La cartella indicata non esiste o non è accessibile.",
								 parent=self)
			return
		if self.finestra_risultati is not None and self.finestra_risultati.winfo_exists():
			self.finestra_risultati.destroy()
		self.finestra_risultati = FinestraRisultati(self, cartella)


if __name__ == "__main__":
	Applicazione().mainloop()
