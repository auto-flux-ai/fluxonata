<?php
// Crée un jeton personnel (portée REST/JSON) pour « rest.api » et l'affiche une seule fois : auth_token=<jeton>.
require_once('/var/www/html/approot.inc.php');
require_once(APPROOT.'/application/startup.inc.php');
UserRights::Login('rest.api');
CMDBObject::SetTrackInfo('Jeton de test Fluxonata');
$oUser = MetaModel::GetObjectFromOQL("SELECT User WHERE login = 'rest.api'", null, true);
$oToken = MetaModel::NewObject('PersonalToken', ['user_id' => $oUser->GetKey(), 'application' => 'Fluxonata', 'scope' => 'REST/JSON']);
$oToken->DBInsert();
$r = new ReflectionProperty($oToken, 'sToken');
$r->setAccessible(true);
echo "auth_token=".$r->getValue($oToken)."\n";
