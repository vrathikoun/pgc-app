/**
 * Google Form « Cours d'essai » — à coller dans l'éditeur Apps Script du formulaire
 * (Formulaire → ⋮ → Éditeur de scripts).
 *
 * Questions attendues (titres exacts) : « Prénom », « Nom », « Email »,
 * « Téléphone » (facultatif, reste dans les réponses), « Créneau » (liste déroulante).
 *
 * Mise en place :
 * 1. Paramètres du projet → Propriétés du script → CRON_SECRET = valeur Render.
 * 2. Exécuter installer() une fois et accepter les autorisations.
 */
const API = 'https://pgc-app.onrender.com';
const SLOT_QUESTION = 'Créneau';

function api_(path, options) {
  const secret = PropertiesService.getScriptProperties().getProperty('CRON_SECRET');
  const res = UrlFetchApp.fetch(API + path, Object.assign({
    headers: { 'X-Cron-Secret': secret },
    muteHttpExceptions: true,
  }, options || {}));
  if (res.getResponseCode() !== 200) {
    throw new Error(path + ' → ' + res.getResponseCode() + ' ' + res.getContentText());
  }
  return JSON.parse(res.getContentText());
}

/** Met à jour la liste des créneaux (déclenché toutes les heures). */
function refreshSlots() {
  const slots = api_('/trials/courses');
  const form = FormApp.getActiveForm();
  const item = form.getItems(FormApp.ItemType.LIST)
    .find(function (i) { return i.getTitle() === SLOT_QUESTION; });
  if (!item) throw new Error('Question « ' + SLOT_QUESTION + ' » introuvable');

  // Libellé affiché → id du cours, relu à la soumission.
  const ids = {};
  slots.forEach(function (s) { ids[s.label] = s.id; });
  PropertiesService.getScriptProperties().setProperty('SLOTS', JSON.stringify(ids));

  if (slots.length) {
    item.asListItem().setChoiceValues(slots.map(function (s) { return s.label; }));
  }
  form.setAcceptingResponses(slots.length > 0);
}

/** Transmet chaque réponse à l'app, qui envoie l'email (QR ou refus). */
function onSubmit(e) {
  const answers = {};
  e.response.getItemResponses().forEach(function (r) {
    answers[r.getItem().getTitle()] = String(r.getResponse()).trim();
  });
  const ids = JSON.parse(PropertiesService.getScriptProperties().getProperty('SLOTS') || '{}');
  const result = api_('/trials', {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({
      first_name: answers['Prénom'] || '',
      last_name: answers['Nom'] || '',
      email: e.response.getRespondentEmail() || answers['Email'] || '',
      course_id: ids[answers[SLOT_QUESTION]] || null,
      form_url: FormApp.getActiveForm().getPublishedUrl(),
    }),
  });
  console.log(answers['Email'] + ' → ' + result.status);
  refreshSlots();
}

/** À lancer une seule fois : crée les deux déclencheurs. */
function installer() {
  ScriptApp.getProjectTriggers().forEach(function (t) { ScriptApp.deleteTrigger(t); });
  const form = FormApp.getActiveForm();
  ScriptApp.newTrigger('onSubmit').forForm(form).onFormSubmit().create();
  ScriptApp.newTrigger('refreshSlots').timeBased().everyHours(1).create();
  refreshSlots();
}
