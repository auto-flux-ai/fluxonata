<?php
// Crée le compte « rest.api » (profil « REST Services User » + Administrator pour essayer toutes les opérations).
require_once('/var/www/html/approot.inc.php');
require_once(APPROOT.'/application/startup.inc.php');
UserRights::Login('admin');
CMDBObject::SetTrackInfo('Compte de test Fluxonata');
$oPerson = MetaModel::NewObject('Person', ['first_name' => 'Api', 'name' => 'Fluxonata', 'org_id' => MetaModel::GetObjectByColumn('Organization', 'name', 'My Company/Department')->GetKey(), 'email' => 'api@example.org']);
$oPerson->DBInsert();
$oUser = MetaModel::NewObject('UserLocal', ['login' => 'rest.api', 'password' => 'Rest-itop-Test1', 'language' => 'FR FR', 'contactid' => $oPerson->GetKey()]);
$oProfiles = $oUser->Get('profile_list');
foreach (['REST Services User', 'Administrator'] as $sName) {
    $oP = MetaModel::GetObjectFromOQL("SELECT URP_Profiles WHERE name = '$sName'", null, true);
    $oLink = MetaModel::NewObject('URP_UserProfile', ['profileid' => $oP->GetKey(), 'reason' => 'test']);
    $oProfiles->AddItem($oLink);
}
$oUser->Set('profile_list', $oProfiles);
$oUser->DBInsert();
echo "ok\n";
