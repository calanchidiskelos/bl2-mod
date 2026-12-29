"""Replay monitor events with a synthetic clock. No processes, network or credentials."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from ingame import server_frontend
from server_alerts import Alerts


_SOLO = "Solo l’host in partita. Mod attive. Raduno e viaggio con E in attesa di ospiti."
_GROUP = "3 giocatori in partita. Mod del gruppo attive. Compagno più lontano a 7894 unità."
_ISSUE = "2 giocatori in partita. Controlla in F8 • Quinto posto, Nemici e bottino (parziale)"
_LINK = "BL2 non risponde al monitor. Verifica il gioco."
_SUSPENDED = "Sessione cambiata. Profilo sospeso fino al prossimo avvio."
_ROLLBACK = "Ripristino non confermato. Controlla il registro di F8 prima di riprovare."
_VERIFY = "Verifico la nuova mappa prima di ripristinare il profilo."
_LOADING = "Caricamento della mappa in corso."
_RESTORED = "Mod ripristinate dopo il cambio mappa. "
_REQUEST = "Avvio di Borderlands 2 richiesto a Steam."
_CRASH = "Arresto anomalo di BL2 (0xC0000005). Riavvio 1/3 tra 15 s."
_MANUAL = "Partita avviata a mano. Per l’avvio automatico torna al menu principale con Salva ed esci."
_CHECKING = "Partita avviata a mano. Verifico il profilo del server."
_NETWORK = "Partita avviata a mano. Modalità Solo amici online non verificata. Controlla la rete in BL2."
_ON_FOOT = "Attendo che l’host sia in mappa e a piedi."


class AlertTests(unittest.TestCase):
    def setUp(self):
        self.time = 0.
        self.alerts = Alerts(clock=lambda:self.time)
        self.alerts.session(987654)

    def poll(self, message, delay=1):
        self.time += delay
        result = self.alerts.status(message)
        self.assertIsInstance(result, tuple)
        for item in result:
            self.assertTrue(item.startswith("BL2 Mod Server\n"))
            self.assertNotIn("987654", item)
            self.assertNotIn("7894", item)
        return result

    def observe_load(self, delta=10, **fields):
        self.time += delta
        row = dict(end=self.time,zone="PrivateMap_987654",pressure=2,fps=49.,
                   over33=2,over50=1,pause_ms=0.,message="private identifier")
        row.update(fields)
        result = self.alerts.performance(row)
        self.assertIsInstance(result,tuple)
        self.assertNotIn("987654",str(result))
        self.assertNotIn("private",str(result).lower())
        return result

    def test_late_duplicate_heartbeat_does_not_break_contiguous_windows(self):
        self.poll(_GROUP)
        self.assertFalse(self.observe_load(10,end=10))
        self.assertFalse(self.observe_load(11,end=20))
        self.assertFalse(self.observe_load(10.2,end=20))
        self.assertIn("Sovraccarico persistente",self.observe_load(.8,end=30)[0])

    def test_load_uses_distinct_windows_and_recovers_only_after_three_good_windows(self):
        self.poll(_GROUP)
        self.assertFalse(self.observe_load())
        for _ in range(30):
            self.assertFalse(self.observe_load(0))
        self.assertFalse(self.observe_load())
        self.assertIn("Sovraccarico persistente",self.observe_load()[0])
        for _ in range(60):
            self.assertFalse(self.observe_load())
        healthy = dict(pressure=0,fps=58.)
        self.assertFalse(self.observe_load(**healthy))
        self.assertFalse(self.observe_load(**healthy))
        self.assertFalse(self.observe_load(pressure=1,fps=55.))
        self.assertFalse(self.observe_load(**healthy))
        self.assertFalse(self.observe_load(**healthy))
        self.assertIn("tornata stabile",self.observe_load(**healthy)[0])
        self.assertFalse(self.observe_load(**healthy))

    def test_repeated_hitches_trigger_even_at_high_fps_but_isolated_spikes_do_not(self):
        self.poll(_SOLO)
        for _ in range(5):
            self.assertFalse(self.observe_load(fps=60.,worker_ms=3200.,ping_ms=520))
            self.assertFalse(self.observe_load(fps=50.,over33=2,over50=2))
            self.assertFalse(self.observe_load(fps=59.,pressure=1,over33=6,over50=4))
        hitches = dict(fps=59.,over33=4,over50=3)
        self.assertFalse(self.observe_load(**hitches))
        self.assertFalse(self.observe_load(**hitches))
        self.assertIn("Sovraccarico",self.observe_load(**hitches)[0])

    def test_load_rejects_gaps_map_changes_and_old_or_malformed_samples(self):
        self.poll(_GROUP)
        for row in (None,{},[],{"pressure":True},{"fps":float("nan")},{"over33":1000},
                    {"over50":-1},{"zone":"unsafe/name"},{"over50":3},{"pause_ms":1800},
                    {"zone":"Different_P"},{"delta":20},{"end":-1},{"end":float("inf")}):
            with self.subTest(row=row):
                self.assertFalse(self.observe_load())
                self.assertFalse(self.observe_load())
                if row:
                    self.assertFalse(self.observe_load(**row))
                else:
                    self.assertFalse(self.alerts.performance(row))
                self.assertFalse(self.observe_load())
                self.assertFalse(self.alerts.performance({}))

    def test_load_pauses_session_replacement_and_replay_cannot_trigger(self):
        for _ in range(4):
            self.assertFalse(self.observe_load())
        self.poll(_SOLO)
        self.assertFalse(self.observe_load())
        self.assertFalse(self.observe_load())
        self.poll(_LOADING)
        self.poll(_SOLO)
        self.assertFalse(self.observe_load())
        self.assertFalse(self.observe_load())
        self.alerts.session(11)
        self.poll(_GROUP)
        self.assertFalse(self.observe_load(0,end=self.time-3))
        self.assertFalse(self.observe_load())
        self.assertFalse(self.observe_load())
        self.assertFalse(self.observe_load(2,end=self.time-1))
        self.assertFalse(self.observe_load(0,end=self.time-20))
        self.assertFalse(self.observe_load())
        self.alerts.stop()
        self.assertFalse(self.observe_load())

    def test_load_cooldown_never_sends_unmatched_recoveries(self):
        self.poll(_GROUP)
        healthy = dict(pressure=0,fps=60.)
        for message,readings in (("Sovraccarico",{}),("tornata stabile",healthy),
                                  (None,{}),(None,healthy)):
            self.assertFalse(self.observe_load(**readings))
            self.assertFalse(self.observe_load(**readings))
            result = self.observe_load(**readings)
            if message:
                self.assertIn(message,result[0])
            else:
                self.assertFalse(result)
        self.assertFalse(self.observe_load(190))
        self.assertFalse(self.observe_load())
        self.assertIn("Sovraccarico",self.observe_load()[0])

    def test_only_a_confirmed_game_announces_start(self):
        self.assertFalse(self.alerts.log("BL2 in esecuzione. Verifica nel gioco che la partita sia pronta."))
        for status in ("BL2 in avvio. Attendo il collegamento al menu del gioco.",
                       "Solo amici online. Salvataggio 3, partita 1. Abbina questo personaggio nel monitor.",
                       _MANUAL, _CHECKING,
                       "Continua richiesto. Attendo il caricamento della mappa.",
                       "Attivo Host permanente.", "Attivo Viaggio con E."):
            self.assertFalse(self.poll(status))
        self.assertIn("Partita avviata", self.poll(_SOLO)[0])
        self.alerts.session(987654)
        for status in (_SOLO, _GROUP, _GROUP.replace("7894", "187"), _SOLO):
            self.assertFalse(self.poll(status))
        self.alerts.session(None)
        self.assertFalse(self.poll(_SOLO))
        self.alerts.session(987654)  # Windows can reuse a PID.
        self.assertIn("Partita avviata", self.poll(_GROUP)[0])

    def test_persistent_startup_blocks_warn_once_without_announcing_a_game(self):
        cases = (
            (_MANUAL, "manuale"), (_NETWORK, "Solo amici online"),
            (server_frontend._TITLE_WAIT, "Premi qualsiasi tasto"),
            (server_frontend._FRIENDS, "Solo amici online"), (server_frontend._REOPEN, "Continua"),
            (server_frontend._SAVE, "personaggio"),
            ("Seleziona in BL2 il personaggio e la partita abbinati al server.", "personaggio"),
            ("Seleziona in BL2 il salvataggio del personaggio abbinato al server.", "personaggio"),
            ("Conferma la difficoltà nel gioco.", "difficoltà"),
            ("Chiudi i dialoghi e torna al menu principale di BL2.", "finestre"),
            ("Chiudi F8 per proseguire.", "F8"), ("Chiudi F8 per completare il profilo.", "F8"),
            ("Chiudi i menu e attendi la fine del caricamento per completare il profilo.", "menu"),
            (_ON_FOOT, "a piedi"),
        )
        for message, cue in cases:
            with self.subTest(message=message):
                self.alerts.stop()
                self.alerts.session(987654)
                self.assertFalse(self.poll(message))
                self.assertFalse(self.poll(message, 19))
                warning, = self.poll(message, 1)
                self.assertIn(cue, warning)
                self.assertNotIn("Partita avviata", warning)
                self.assertFalse(self.poll(message, 600))
                self.assertFalse(self.poll(_CHECKING))
                self.assertIn("Partita avviata", self.poll(_GROUP)[0])
                self.assertFalse(self.poll(_GROUP, 6))

    def test_intro_and_blocked_start_have_independent_delays_but_one_notice(self):
        self.assertFalse(self.poll(server_frontend._WAIT))
        self.assertFalse(self.poll(server_frontend._WAIT, 119))
        self.assertFalse(self.poll(_NETWORK))
        self.assertFalse(self.poll(_NETWORK, 19))
        self.assertIn("Solo amici online", self.poll(_NETWORK, 1)[0])
        for message in (server_frontend._WAIT, _MANUAL, "Chiudi F8 per proseguire."):
            self.assertFalse(self.poll(message))
            self.assertFalse(self.poll(message, 300))
        self.alerts.session(None)
        self.alerts.session(987654)
        self.assertFalse(self.poll(server_frontend._WAIT))
        notice, = self.poll(server_frontend._WAIT, 120)
        self.assertIn("Continua", notice)
        self.assertIn("Premi qualsiasi tasto", notice)
        self.assertFalse(self.poll(_MANUAL))
        self.assertFalse(self.poll(_MANUAL, 30))

    def test_network_guidance_matches_the_supported_modes_of_the_game_build(self):
        for message, public in (
            (_NETWORK, False),
            ("Avvio sospeso. Scegli «Solo amici online» in Opzioni di rete → Modalità rete.", False),
            ("Partita avviata a mano. Modalità online non verificata. Controlla la rete in BL2.", True),
            ("Avvio sospeso. Scegli «Solo amici online» o «Pubblica online» in Opzioni di rete → Modalità rete.", True),
        ):
            with self.subTest(message=message):
                self.alerts.stop()
                self.alerts.session(987654)
                self.assertFalse(self.poll(message))
                notice, = self.poll(message, 20)
                self.assertIn("Solo amici online", notice)
                self.assertEqual("Pubblica online" in notice, public)
                self.assertFalse(self.poll(message, 300))

    def test_no_startup_warning_for_setup_manual_verification_or_playing_in_a_vehicle(self):
        for message in (_CHECKING, _NETWORK + " 987654",
                        "Solo amici online. Salvataggio 3, partita 1. Abbina questo personaggio nel monitor.",
                        "Profilo automatico fermato da F8. Controlla lo stato delle mod."):
            self.assertFalse(self.poll(message))
            self.assertFalse(self.poll(message, 600))
        self.assertFalse(self.poll(_NETWORK))
        self.assertFalse(self.poll(_CHECKING, 19))
        self.assertIn("Partita avviata", self.poll(_SOLO)[0])
        self.assertFalse(self.poll(_ON_FOOT))
        self.assertFalse(self.poll(_ON_FOOT, 300))
        self.assertFalse(self.poll(_SOLO))

    def test_normal_map_transition_and_intentional_pauses_are_silent(self):
        self.poll(_SOLO)
        for status in (_LOADING, _VERIFY, _LINK, "Attivo Nemici e bottino.", _SOLO,
                       "Chiudi F8 per completare il profilo.",
                       "Profilo automatico fermato da F8. Controlla lo stato delle mod."):
            self.assertFalse(self.poll(status))
            self.assertFalse(self.poll(status, 8))
        self.assertFalse(self.poll(_SOLO, 240))

    def test_deathtrap_failure_preserves_other_module_alerts(self):
        message = "2 giocatori in partita. Controlla in F8 • Deathtrap, Quinto posto"
        self.assertIn("Partita avviata", self.poll(message)[0])
        notice = self.poll(message, 20)[0]
        self.assertIn("Deathtrap", notice)
        self.assertIn("Quinto posto", notice)

    def test_unavailable_party_teleport_is_identified(self):
        message = "Solo l’host in partita. Controlla in F8 • Teleport per tutti"
        self.assertIn("Partita avviata", self.poll(message)[0])
        self.assertIn("Teleport per tutti", self.poll(message, 20)[0])

    def test_dialog_skip_is_recognized_even_with_another_missing_mod(self):
        message = "2 giocatori in partita. Controlla in F8 • Salta dialoghi, Raduno"
        self.assertIn("Partita avviata", self.poll(message)[0])
        self.assertIn("Salta dialoghi, Raduno", self.poll(message, 20)[0])

    def test_periodic_backup_alert_is_distinct_bounded_and_reports_recovery(self):
        failed = "Solo l’host in partita. Controlla in F8 • Backup periodico non riuscito"
        self.poll(_SOLO)
        self.assertFalse(self.poll(failed))
        warning, = self.poll(failed, 20)
        self.assertIn("Backup periodico non riuscito", warning)
        self.assertNotIn("mod sono spente", warning)
        self.assertFalse(self.poll(failed, 90))
        self.assertFalse(self.poll(_SOLO))
        self.assertIn("Backup periodico verificato", self.poll(_SOLO, 5)[0])

    def test_periodic_backup_warning_is_not_silenced_by_an_existing_mod_problem(self):
        self.poll(_ISSUE)
        self.assertIn("Quinto posto", self.poll(_ISSUE, 20)[0])
        failed = _ISSUE.replace("• ", "• Backup periodico non riuscito, ")
        self.assertFalse(self.poll(failed+", campo non previsto"))
        self.assertFalse(self.poll(failed+", campo non previsto", 60))
        self.assertFalse(self.poll(failed))
        warning, = self.poll(failed,20)
        self.assertIn("Backup periodico non riuscito",warning)
        self.assertIn("Quinto posto",warning)
        self.assertIn("Backup periodico verificato",self.poll(_ISSUE)[0])
        self.assertFalse(self.poll(failed))
        self.assertIn("Backup periodico non riuscito",self.poll(failed,20)[0])

    def test_first_game_with_partial_mods_does_not_claim_success(self):
        start, = self.poll(_ISSUE)
        self.assertIn("Partita avviata", start)
        self.assertNotIn("sono attive", start)
        self.assertFalse(self.poll(_ISSUE, 19))
        warning, = self.poll(_ISSUE + " Compagno più lontano a 7894 unità.", 1)
        self.assertIn("Nemici e bottino (parziale)", warning)
        self.assertIn("Quinto posto", warning)
        self.assertFalse(self.poll(_ISSUE.replace("2 giocatori", "5 giocatori"), 90))
        self.assertFalse(self.poll(_ISSUE.replace("parziale", "in attesa"), 60))

    def test_missing_farm_parts_only_forward_fixed_labels(self):
        alert = _ISSUE + ", Gruppi di nemici, Bottino extra, Rilascio standard, Raccolta automatica"
        self.assertFalse(self.poll(alert + ", campo non previsto"))
        self.assertFalse(self.poll(alert + ", campo non previsto", 21))
        self.poll(alert)
        message, = self.poll(alert,20)
        self.assertIn("Gruppi di nemici, Bottino extra, Rilascio standard, Raccolta automatica",message)
        self.assertFalse(self.poll(_GROUP))
        self.assertIn("Partita operativa",self.poll(_GROUP,5)[0])

    def test_unconfirmed_rollback_after_partial_farm_has_its_own_warning(self):
        issue = "2 giocatori in partita. Controlla in F8 • Nemici e bottino (parziale), Gruppi di nemici"
        self.poll(_GROUP)
        self.assertFalse(self.poll(issue))
        self.assertIn("Gruppi di nemici", self.poll(issue, 20)[0])
        self.assertFalse(self.poll(_LOADING))
        self.assertFalse(self.poll(_ROLLBACK))
        self.assertFalse(self.poll(_ROLLBACK, 19))
        notice, = self.poll(_ROLLBACK)
        self.assertIn("Profilo automatico sospeso. Ripristino non confermato.", notice)
        self.assertIn("F8 → 5 → 2 → 2", notice)
        self.assertIn("Avvia host", notice)
        self.assertNotIn("Gruppi di nemici", notice)
        self.assertFalse(self.poll(_ROLLBACK, 300))
        self.assertFalse(self.poll(_GROUP))
        self.assertIn("Partita operativa", self.poll(_GROUP, 5)[0])

    def test_only_exact_rollback_module_notices_identify_the_affected_mod(self):
        labels = ("Gruppi di nemici", "Bottino extra", "Rilascio standard", "Raccolta automatica",
                  "Raduno", "Quinto posto", "Viaggio con E", "Deathtrap")
        for label in labels:
            with self.subTest(label=label):
                self.alerts.stop()
                self.alerts.session(987654)
                message = _ROLLBACK + " Modulo coinvolto • " + label
                self.assertFalse(self.poll(message))
                notice, = self.poll(message, 20)
                self.assertIn(f"Ripristino non confermato per «{label}».", notice)
                self.assertIn("F8 → 5 → 2 → 2", notice)
                self.assertIn("Avvia host", notice)
                self.assertFalse(self.poll(message, 300))

    def test_rollback_rejects_modified_suffixes_and_unrelated_approved_labels(self):
        for suffix in ("Modulo coinvolto • Raduno", " Modulo coinvolto • raduno", " Modulo coinvolto • ",
                       " Modulo coinvolto • Raduno.", " Modulo coinvolto • Raduno 987654",
                       " Modulo coinvolto • Raduno, Quinto posto", " Modulo coinvolto • Salta dialoghi",
                       " Modulo coinvolto • Host permanente", " Modulo coinvolto • Raduno\n987654"):
            with self.subTest(suffix=suffix):
                self.assertFalse(self.poll(_ROLLBACK + suffix))
                self.assertFalse(self.poll(_ROLLBACK + suffix, 300))

    def test_suspension_notices_only_relay_known_reasons_and_actions(self):
        cases = (
            (_SUSPENDED, "sessione dell’host", "Avvia host"),
            ("Menu di BL2 non disponibile. Profilo sospeso.", "non disponibile", "installato"),
            ("Caricamento non confermato. Profilo sospeso. Verifica BL2.", "Caricamento", "scelta"),
            ("Attivazione non confermata. Controlla il registro di F8.", "Attivazione", "F8 → 5 → 2 → 3"),
            (_ROLLBACK, "Ripristino", "F8 → 5 → 2 → 2"),
            ("Host permanente non attivo. Controlla il backup e il registro in F8.", "Host permanente", "backup"),
            ("Menu di BL2 non riconosciuto. Avvio automatico sospeso.", "non riconosciuto", "Continua"),
            ("Continua non confermato. Verifica il menu sul server.", "Continua", "menu principale"),
            ("Personaggio o partita diversi da quelli scelti per il server.", "salvataggio", "personaggio"),
        )
        for message, reason, action in cases:
            with self.subTest(message=message):
                self.alerts.stop()
                self.alerts.session(987654)
                self.assertFalse(self.poll(message + " 987654"))
                self.assertFalse(self.poll(message + " 987654", 300))
                self.assertFalse(self.poll(message))
                notice, = self.poll(message, 20)
                self.assertIn("Profilo automatico sospeso.", notice)
                self.assertIn(reason, notice)
                self.assertIn(action, notice)
                self.assertFalse(self.poll(message, 300))

    def test_persistent_conditions_recover_only_after_stable_health(self):
        for issue, delay in ((_ISSUE, 20), (_LINK, 45), (_SUSPENDED, 20), (_LOADING, 120)):
            with self.subTest(issue=issue):
                self.alerts.stop()
                self.alerts.session(987654)
                self.poll(_GROUP)
                self.assertFalse(self.poll(issue))
                self.assertFalse(self.poll(issue, delay-1))
                self.assertEqual(len(self.poll(issue)), 1)
                self.assertFalse(self.poll(issue, 3600))
                self.assertFalse(self.poll(_SOLO))
                self.assertFalse(self.poll(_GROUP, 4))
                self.assertFalse(self.poll(issue))
                self.assertFalse(self.poll(issue, 3600))
                self.assertFalse(self.poll(_GROUP))
                self.assertIn("operativa", self.poll(_SOLO, 5)[0])
                self.assertFalse(self.poll(_SOLO, 3600))
                self.assertFalse(self.poll(issue))
                self.assertTrue(self.poll(issue, delay))

    def test_multiple_loading_stages_share_one_timer(self):
        self.poll("Continua richiesto. Attendo il caricamento della mappa.")
        self.assertFalse(self.poll(_LOADING, 80))
        self.assertFalse(self.poll(_VERIFY, 39))
        self.assertIn("due minuti", self.poll("Attendo i dati della partita. Verifica la mappa in BL2.")[0])
        self.assertFalse(self.poll(_LOADING, 180))
        start, = self.poll(_SOLO)
        self.assertIn("Partita avviata", start)
        self.assertFalse(self.poll(_GROUP, 45))

    def test_transient_issue_and_normal_termination_do_not_warn(self):
        self.poll(_SOLO)
        self.assertFalse(self.poll(_ISSUE))
        self.assertFalse(self.poll(_SOLO, 25))
        self.assertFalse(self.poll(_ISSUE))
        self.assertFalse(self.poll(_ISSUE, 19))
        self.assertFalse(self.poll(_SUSPENDED))
        self.assertFalse(self.alerts.session(None))
        self.assertFalse(self.alerts.log("BL2 chiuso normalmente. Monitoraggio terminato."))
        self.assertFalse(self.poll(_SUSPENDED, 180))
        self.assertFalse(self.alerts.log(_CRASH))

    def test_only_confirmed_map_restoration_is_reported_once(self):
        self.poll(_GROUP)
        self.assertFalse(self.poll(_VERIFY))
        self.assertFalse(self.poll(_GROUP))
        self.assertFalse(self.poll(_RESTORED + _ISSUE))
        notice, = self.poll(_RESTORED + _SOLO)
        self.assertIn("cambio mappa", notice)
        self.assertFalse(self.poll(_RESTORED + _GROUP))
        self.assertFalse(self.poll(_GROUP))
        self.assertFalse(self.poll(_VERIFY))
        self.assertTrue(self.poll(_RESTORED + _GROUP))

    def test_confirmed_restart_and_retry_limit(self):
        self.poll(_SOLO)
        for attempt, delay in enumerate((15, 45, 120), 1):
            self.assertFalse(self.alerts.session(None))
            event = f"Arresto anomalo di BL2 (0xE06D7363). Riavvio {attempt}/3 tra {delay} s."
            text, = self.alerts.log(event)
            self.assertIn(f"{attempt}/3", text)
            self.assertIn(f"{delay} secondi", text)
            self.assertNotIn("E06D7363", text)
            self.assertFalse(self.alerts.log(event))
            self.assertFalse(self.alerts.log(_REQUEST))
            self.assertFalse(self.alerts.session(1200+attempt))
            self.assertFalse(self.poll(_LOADING))
            self.assertIn("riavvio automatico", self.poll(_SOLO)[0])
        self.alerts.session(None)
        event = "Raggiunto il limite di riavvii. Controlla BL2."
        self.assertIn("Esauriti", self.alerts.log(event)[0])
        self.assertFalse(self.alerts.log(event))

    def test_unknown_exit_does_not_claim_a_crash_or_restart(self):
        self.alerts.session(None)
        text, = self.alerts.log("Uscita di BL2 non riconosciuta (0xC000013A). Nessun riavvio.")
        self.assertIn("esito sconosciuto", text)
        self.assertNotIn("anomalo", text)
        self.assertNotIn("0x", text)

    def test_failed_restart_reports_failure_without_claiming_recovery(self):
        self.alerts.session(None)
        self.alerts.log(_CRASH)
        self.alerts.log(_REQUEST)
        event = "BL2 non rilevato entro due minuti. Controlla la finestra di Steam."
        self.assertIn("fermato", self.alerts.log(event)[0])
        self.assertFalse(self.alerts.log(event))
        self.assertFalse(self.poll(_GROUP))

    def test_stop_clears_queued_events_and_allows_reuse(self):
        self.poll(_GROUP)
        self.alerts.session(None)
        self.alerts.log(_CRASH)
        self.assertFalse(self.alerts.stop())
        self.assertFalse(self.alerts.log(_CRASH))
        self.assertFalse(self.poll(_SUSPENDED, 300))
        self.assertFalse(self.poll(_GROUP))
        self.alerts.session(987654)
        self.assertIn("Partita avviata", self.poll(_SOLO)[0])

    def test_unknown_text_private_identifiers_and_malformed_inputs_are_not_relayed(self):
        secret = r"private C:\Users\player\game 987654"
        for status in (None, {}, "", "x"*500, secret, _RESTORED + secret, _GROUP + secret,
                       _SOLO + "\n" + secret, "2 giocatori in partita. Controlla in F8 • " + secret,
                       "1 giocatori in partita. Mod del gruppo attive.", _SUSPENDED + secret):
            self.assertFalse(self.poll(status))
            self.assertFalse(self.poll(status, 200))
            self.assertFalse(self.alerts.log(status))
        self.alerts.session(None)
        self.assertFalse(self.alerts.log(_CRASH + secret))
        self.assertFalse(self.alerts.log(_CRASH.replace("15 s.", "120 s.")))
        self.assertFalse(self.alerts.log(_CRASH.replace("1/3", "7/3")))
        for pid in (None, 0, True, 2**32, secret):
            self.assertFalse(self.alerts.session(pid))
            self.assertFalse(self.poll(_SOLO))
