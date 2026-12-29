'use strict';
// Static, local translations. No translation service, language detection API or storage.
const COPY = {
 en: {
  title:'Your stay', tag:'Fictional pilot', heading:'How was your stay?', intro:'Help us improve.',
  'language-label':'Language', 'rating-label':'Overall experience', poor:'1 — Poor', excellent:'5 — Excellent',
  'comment-label':'Your feedback', optional:'Optional', placeholder:'Use fictional details only',
  privacy:'Do not include real names, booking details, medical or payment information.',
  'invite-label':'I agree to receive an invitation to leave an honest public review.',
  'contact-label':'I agree to be contacted about my feedback.', 'email-label':'Fictional email',
  'email-hint':'Only @example.invalid addresses are accepted in this test.',
  footer:'Local development only. No real guest data. Not an emergency reporting channel.',
  loadingProperty:'Loading property…', connecting:'Connecting to local preview…', unavailable:'Property not available',
  unknown:'Choose a known property link from the pilot guide.', offline:'Local server unavailable.',
  live:'Synthetic live test — local workflow and Mailpit only.', demo:'Demo — inputs are validated but never stored or sent.',
  submit:'Submit feedback', submitting:'Submitting test…', retry:'Retry same submission', completed:'Test completed',
  busy:'Local service busy. Wait before retrying the same submission.',
  invalid:'Invalid feedback. Check the rating, length, consent and fictional email.',
  uncertain:'Outcome unknown. Retry the identical submission; this preserves its event ID.',
  createError:'Unable to start a submission. Reload the local preview and try again.',
  demoDone:'Demo complete. Nothing was stored or sent.', liveDone:'Test accepted by the local workflow. Thank you!',
  linked:'Connected demo — aggregate counts stay in memory until restart. No email is sent.', linkedDone:'Test counted in the local staff dashboard. Thank you!', linkedFull:'Demo is full. Restart the local preview before submitting again.',
  restart:'Start a new test'
 },
 hr: {
  title:'Vaš boravak', tag:'Probni obrazac', heading:'Kako vam je bilo tijekom boravka?', intro:'Pomozite nam poboljšati uslugu.',
  'language-label':'Jezik', 'rating-label':'Ukupni dojam', poor:'1 — Loše', excellent:'5 — Odlično',
  'comment-label':'Vaši dojmovi', optional:'Neobavezno', placeholder:'Unesite samo izmišljene podatke',
  privacy:'Ne unosite stvarna imena, podatke o rezervaciji, zdravlju ili plaćanju.',
  'invite-label':'Pristajem primiti poziv za ostavljanje iskrene javne recenzije.',
  'contact-label':'Pristajem da me kontaktirate u vezi s mojim dojmovima.', 'email-label':'Izmišljena adresa e-pošte',
  'email-hint':'U ovom su testu dopuštene samo adrese @example.invalid.',
  footer:'Samo lokalni razvoj. Bez stvarnih podataka gostiju. Nije kanal za hitne slučajeve.',
  loadingProperty:'Učitavanje objekta…', connecting:'Povezivanje s lokalnim pregledom…', unavailable:'Objekt nije dostupan',
  unknown:'Odaberite poznatu poveznicu objekta iz vodiča za testiranje.', offline:'Lokalni poslužitelj nije dostupan.',
  live:'Test s izmišljenim podacima — samo lokalni tijek rada i Mailpit.', demo:'Demo — unosi se provjeravaju, ali se ne pohranjuju niti šalju.',
  submit:'Pošalji dojmove', submitting:'Slanje testa…', retry:'Ponovi isto slanje', completed:'Test dovršen',
  busy:'Lokalna usluga je zauzeta. Pričekajte prije ponovnog slanja istog unosa.',
  invalid:'Neispravan unos. Provjerite ocjenu, duljinu, privolu i izmišljenu adresu e-pošte.',
  uncertain:'Ishod nije poznat. Ponovite isto slanje kako bi se zadržao ID događaja.',
  createError:'Slanje nije moguće započeti. Ponovno učitajte lokalni pregled i pokušajte ponovno.',
  demoDone:'Demo dovršen. Ništa nije pohranjeno ni poslano.', liveDone:'Lokalni tijek rada prihvatio je test. Hvala!',
  linked:'Povezani demo — zbirni podaci ostaju u memoriji do ponovnog pokretanja. E-pošta se ne šalje.', linkedDone:'Test je uračunat u lokalnu nadzornu ploču osoblja. Hvala!', linkedFull:'Demo je popunjen. Ponovno pokrenite lokalni pregled prije slanja.',
  restart:'Pokreni novi test'
 },
 de: {
  title:'Ihr Aufenthalt', tag:'Test mit fiktiven Daten', heading:'Wie war Ihr Aufenthalt?', intro:'Helfen Sie uns, besser zu werden.',
  'language-label':'Sprache', 'rating-label':'Gesamteindruck', poor:'1 — Schlecht', excellent:'5 — Ausgezeichnet',
  'comment-label':'Ihre Rückmeldung', optional:'Optional', placeholder:'Nur fiktive Angaben verwenden',
  privacy:'Geben Sie keine echten Namen, Buchungs-, Gesundheits- oder Zahlungsdaten an.',
  'invite-label':'Ich möchte eine Einladung zu einer ehrlichen öffentlichen Bewertung erhalten.',
  'contact-label':'Ich bin damit einverstanden, zu meiner Rückmeldung kontaktiert zu werden.', 'email-label':'Fiktive E-Mail-Adresse',
  'email-hint':'In diesem Test sind nur Adressen mit @example.invalid erlaubt.',
  footer:'Nur lokale Entwicklung. Keine echten Gästedaten. Kein Kanal für Notfälle.',
  loadingProperty:'Unterkunft wird geladen…', connecting:'Verbindung zur lokalen Vorschau…', unavailable:'Unterkunft nicht verfügbar',
  unknown:'Wählen Sie einen bekannten Unterkunftslink aus der Testanleitung.', offline:'Lokaler Server nicht verfügbar.',
  live:'Test mit fiktiven Daten — nur lokaler Workflow und Mailpit.', demo:'Demo — Eingaben werden geprüft, aber weder gespeichert noch gesendet.',
  submit:'Rückmeldung senden', submitting:'Test wird gesendet…', retry:'Dieselbe Eingabe erneut senden', completed:'Test abgeschlossen',
  busy:'Der lokale Dienst ist ausgelastet. Warten Sie vor dem erneuten Senden derselben Eingabe.',
  invalid:'Ungültige Eingabe. Prüfen Sie Bewertung, Länge, Einwilligung und fiktive E-Mail-Adresse.',
  uncertain:'Ergebnis unbekannt. Senden Sie dieselbe Eingabe erneut; ihre Ereignis-ID bleibt erhalten.',
  createError:'Die Übermittlung konnte nicht gestartet werden. Laden Sie die lokale Vorschau neu und versuchen Sie es erneut.',
  demoDone:'Demo abgeschlossen. Nichts wurde gespeichert oder gesendet.', liveDone:'Der lokale Workflow hat den Test angenommen. Vielen Dank!',
  linked:'Verbundene Demo — aggregierte Daten bleiben bis zum Neustart im Speicher. Keine E-Mail wird gesendet.', linkedDone:'Der Test wurde im lokalen Personal-Dashboard gezählt. Vielen Dank!', linkedFull:'Die Demo ist voll. Starten Sie die lokale Vorschau neu.',
  restart:'Neuen Test starten'
 },
 it: {
  title:'Il tuo soggiorno', tag:'Test con dati fittizi', heading:'Com’è stato il tuo soggiorno?', intro:'Aiutaci a migliorare.',
  'language-label':'Lingua', 'rating-label':'Esperienza complessiva', poor:'1 — Scarsa', excellent:'5 — Eccellente',
  'comment-label':'Il tuo feedback', optional:'Facoltativo', placeholder:'Usa solo dati fittizi',
  privacy:'Non inserire nomi reali, dati di prenotazione, sanitari o di pagamento.',
  'invite-label':'Acconsento a ricevere un invito a lasciare una recensione pubblica sincera.',
  'contact-label':'Acconsento a essere contattato in merito al mio feedback.', 'email-label':'Indirizzo email fittizio',
  'email-hint':'In questo test sono accettati solo gli indirizzi @example.invalid.',
  footer:'Solo sviluppo locale. Nessun dato reale degli ospiti. Non è un canale per le emergenze.',
  loadingProperty:'Caricamento della struttura…', connecting:'Connessione all’anteprima locale…', unavailable:'Struttura non disponibile',
  unknown:'Scegli un link valido della struttura dalla guida al test.', offline:'Server locale non disponibile.',
  live:'Test con dati fittizi — solo flusso di lavoro locale e Mailpit.', demo:'Demo — i dati sono verificati, ma non salvati né inviati.',
  submit:'Invia feedback', submitting:'Invio del test…', retry:'Riprova lo stesso invio', completed:'Test completato',
  busy:'Servizio locale occupato. Attendi prima di riprovare lo stesso invio.',
  invalid:'Feedback non valido. Controlla valutazione, lunghezza, consenso ed email fittizia.',
  uncertain:'Esito sconosciuto. Riprova lo stesso invio per conservare l’ID evento.',
  createError:'Impossibile iniziare l’invio. Ricarica l’anteprima locale e riprova.',
  demoDone:'Demo completata. Nessun dato è stato salvato o inviato.', liveDone:'Il flusso di lavoro locale ha accettato il test. Grazie!',
  linked:'Demo collegata — i dati aggregati restano in memoria fino al riavvio. Nessuna email viene inviata.', linkedDone:'Test conteggiato nel pannello locale del personale. Grazie!', linkedFull:'La demo è piena. Riavvia l’anteprima locale.',
  restart:'Avvia un nuovo test'
 },
 es: {
  title:'Tu estancia', tag:'Prueba con datos ficticios', heading:'¿Cómo fue tu estancia?', intro:'Ayúdanos a mejorar.',
  'language-label':'Idioma', 'rating-label':'Experiencia general', poor:'1 — Mala', excellent:'5 — Excelente',
  'comment-label':'Tus comentarios', optional:'Opcional', placeholder:'Usa solo datos ficticios',
  privacy:'No incluyas nombres reales, datos de reservas, médicos ni de pago.',
  'invite-label':'Acepto recibir una invitación para publicar una reseña pública honesta.',
  'contact-label':'Acepto que se pongan en contacto conmigo sobre mis comentarios.', 'email-label':'Correo electrónico ficticio',
  'email-hint':'En esta prueba solo se aceptan direcciones @example.invalid.',
  footer:'Solo desarrollo local. Sin datos reales de huéspedes. No es un canal de emergencias.',
  loadingProperty:'Cargando alojamiento…', connecting:'Conectando con la vista previa local…', unavailable:'Alojamiento no disponible',
  unknown:'Elige un enlace de alojamiento válido de la guía de pruebas.', offline:'Servidor local no disponible.',
  live:'Prueba con datos ficticios — solo flujo de trabajo local y Mailpit.', demo:'Demo — se validan los datos, pero no se guardan ni se envían.',
  submit:'Enviar comentarios', submitting:'Enviando prueba…', retry:'Reintentar el mismo envío', completed:'Prueba completada',
  busy:'Servicio local ocupado. Espera antes de reintentar el mismo envío.',
  invalid:'Comentarios no válidos. Comprueba valoración, longitud, consentimiento y correo ficticio.',
  uncertain:'Resultado desconocido. Reintenta el mismo envío para conservar su ID de evento.',
  createError:'No se pudo iniciar el envío. Recarga la vista previa local y vuelve a intentarlo.',
  demoDone:'Demo completada. No se guardó ni envió nada.', liveDone:'El flujo de trabajo local aceptó la prueba. ¡Gracias!',
  linked:'Demo conectada — los datos agregados permanecen en memoria hasta reiniciar. No se envían correos.', linkedDone:'Prueba contabilizada en el panel local del personal. ¡Gracias!', linkedFull:'La demo está llena. Reinicia la vista previa local.',
  restart:'Iniciar una nueva prueba'
 },
 ja: {
  title:'ご滞在について', tag:'架空データでのテスト', heading:'ご滞在はいかがでしたか？', intro:'サービス向上のため、ご意見をお聞かせください。',
  'language-label':'言語', 'rating-label':'総合評価', poor:'1 — 不満', excellent:'5 — 大変満足',
  'comment-label':'ご意見・ご感想', optional:'任意', placeholder:'架空の情報のみ入力してください',
  privacy:'実際のお名前、予約情報、医療情報、支払い情報は入力しないでください。',
  'invite-label':'率直な公開レビューの投稿依頼を受け取ることに同意します。',
  'contact-label':'このご意見について連絡を受けることに同意します。', 'email-label':'架空のメールアドレス',
  'email-hint':'このテストでは @example.invalid のアドレスのみ使用できます。',
  footer:'ローカル開発専用。実際の宿泊客データは使用しないでください。緊急連絡用ではありません。',
  loadingProperty:'施設情報を読み込み中…', connecting:'ローカルプレビューに接続中…', unavailable:'施設情報を利用できません',
  unknown:'テストガイドに記載された有効な施設リンクを選んでください。', offline:'ローカルサーバーに接続できません。',
  live:'架空データによるテスト — ローカルのワークフローと Mailpit のみ。', demo:'デモ — 入力内容は検証されますが、保存も送信もされません。',
  submit:'意見を送信', submitting:'テストを送信中…', retry:'同じ内容で再送信', completed:'テスト完了',
  busy:'ローカルサービスが混み合っています。少し待ってから同じ内容で再送信してください。',
  invalid:'入力内容が無効です。評価、文字数、同意項目、架空のメールアドレスを確認してください。',
  uncertain:'送信結果が不明です。同じ内容で再送信するとイベント ID が維持されます。',
  createError:'送信を開始できませんでした。ローカルプレビューを再読み込みして、もう一度お試しください。',
  demoDone:'デモが完了しました。保存・送信は行われていません。', liveDone:'ローカルのワークフローがテストを受け付けました。ありがとうございます！',
  linked:'連携デモ — 集計データは再起動までメモリに保持されます。メールは送信されません。', linkedDone:'テスト結果がローカルのスタッフ画面に集計されました。ありがとうございます！', linkedFull:'デモの上限に達しました。ローカルプレビューを再起動してください。',
  restart:'新しいテストを開始'
 }
};

const el = id => document.getElementById(id);
const STATIC = ['tag','heading','intro','language-label','rating-label','poor','excellent',
 'comment-label','optional','privacy','invite-label','contact-label','email-label','email-hint','footer','restart'];
let property = null, propertyName = null, propertyKey = 'loadingProperty';
let pending = null, finished = false, submitting = false;
let modeKey = 'connecting', statusKey = null, submitKey = 'submit';

function preferredLanguage(languages) {
 for (const language of languages || []) {
  const base = String(language).toLowerCase().split('-')[0];
  if (Object.hasOwn(COPY, base)) return base;
 }
 return 'en';
}
function language() {
 const selected = el('language').value;
 return Object.hasOwn(COPY, selected) ? selected : 'en';
}
function render() {
 const lang = language(), copy = COPY[lang];
 document.documentElement.lang = lang;
 document.title = 'GuestPulse — ' + copy.title;
 for (const id of STATIC) el(id).textContent = copy[id];
 el('comment').placeholder = copy.placeholder;
 el('property').textContent = propertyName ?? copy[propertyKey];
 el('mode').textContent = copy[modeKey];
 el('status').textContent = statusKey ? copy[statusKey] : '';
 el('submit').textContent = copy[submitKey];
 el('fields').disabled = !property || !!pending || finished;
 el('submit').disabled = !property || submitting || finished;
 el('language').disabled = !!pending || submitting;
 el('restart').hidden = !finished;
}
function consent() {
 const on = el('invite').checked || el('contact').checked;
 el('email-block').hidden = !on;
 el('email').required = on;
 if (!on) el('email').value = '';
}
function resetForm() {
 const selected = language();
 el('form').reset();
 el('language').value = selected;
 consent();
}
async function start() {
 try {
  const response = await fetch('/api/properties', {cache:'no-store'});
  if (!response.ok) throw Error();
  const data = await response.json(), id = new URLSearchParams(location.search).get('property');
  if (!data.properties || !['demo','synthetic-live','linked-demo'].includes(data.mode)) throw Error();
  if (!id || !Object.hasOwn(data.properties, id)) {
   propertyKey = 'unavailable'; modeKey = 'unknown'; render(); return;
  }
  if (typeof data.properties[id].name !== 'string') throw Error();
  property = id; propertyName = data.properties[id].name;
  modeKey = data.mode === 'synthetic-live' ? 'live' : data.mode === 'linked-demo' ? 'linked' : 'demo';
 } catch {
  propertyKey = 'unavailable'; modeKey = 'offline';
 }
 render();
}
async function submit(e) {
 e.preventDefault();
 if (!property || finished || submitting) return;
 if (!pending) {
  const rating = el('form').querySelector('input[name=rating]:checked');
  if (!rating) return;
  try {
   // Browser must provide secure randomness; never substitute a weak event ID.
   pending = {property_id:property, event_id:crypto.randomUUID(), rating:Number(rating.value),
    feedback_text:el('comment').value, language:language(), guest_email:el('email').value,
    review_invite_consent:el('invite').checked, contact_consent:el('contact').checked};
  } catch {
   statusKey = 'createError'; render(); return;
  }
 }
 submitting = true; statusKey = 'submitting'; render();
 const controller = new AbortController();
 const timeout = setTimeout(() => controller.abort(), 25000);
 try {
  const r = await fetch('/api/feedback', {method:'POST', headers:{'Content-Type':'application/json'},
   body:JSON.stringify(pending), signal:controller.signal});
  if (r.status === 429 || r.status === 503) {
   statusKey = 'busy'; submitKey = 'retry'; return;
  }
  if (r.status === 400) {
   // Explicit rejection permits editing; never display server-provided error text.
   pending = null; statusKey = 'invalid'; submitKey = 'submit'; return;
  }
  const d = await r.json();
  if (r.status === 409 && d.status === 'linked_full' && modeKey === 'linked') {
   finished = true; pending = null; resetForm(); statusKey = 'linkedFull'; submitKey = 'completed'; return;
  }
  if (!r.ok || !['demo','processed','duplicate_suppressed','linked_demo','linked_duplicate'].includes(d.status)) throw Error();
  finished = true; pending = null; resetForm();
  statusKey = d.status === 'demo' ? 'demoDone' : ['linked_demo','linked_duplicate'].includes(d.status) ? 'linkedDone' : 'liveDone';
  submitKey = 'completed';
 } catch {
  statusKey = 'uncertain'; submitKey = 'retry';
 } finally {
  clearTimeout(timeout); submitting = false; render();
 }
}
el('language').value = preferredLanguage(navigator.languages?.length ? navigator.languages : [navigator.language]);
el('language').addEventListener('change', render);
el('invite').addEventListener('change', consent);
el('contact').addEventListener('change', consent);
el('form').addEventListener('submit', submit);
el('restart').addEventListener('click', () => {
 finished = false; pending = null; resetForm(); statusKey = null; submitKey = 'submit'; render();
});
consent(); render();
const ready = start();
