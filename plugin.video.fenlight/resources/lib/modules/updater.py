# -*- coding: utf-8 -*-
import os
import json
import requests
import shutil
import time
import sqlite3 as database
from zipfile import ZipFile
from caches.settings_cache import get_setting, set_setting
from modules.utils import string_alphanum_to_num, unzip
from modules import kodi_utils 
logger, sleep = kodi_utils.logger, kodi_utils.sleep

translate_path, osPath, delete_file, execute_builtin, get_icon = kodi_utils.translate_path, kodi_utils.osPath, kodi_utils.delete_file, kodi_utils.execute_builtin, kodi_utils.get_icon
notification, show_text, confirm_dialog = kodi_utils.notification, kodi_utils.show_text, kodi_utils.confirm_dialog
addon_version, confirm_dialog, ok_dialog = kodi_utils.addon_version, kodi_utils.confirm_dialog, kodi_utils.ok_dialog
update_local_addons, disable_enable_addon, close_all_dialog = kodi_utils.update_local_addons, kodi_utils.disable_enable_addon, kodi_utils.close_all_dialog
select_dialog, show_busy_dialog, hide_busy_dialog = kodi_utils.select_dialog, kodi_utils.show_busy_dialog, kodi_utils.hide_busy_dialog

packages_dir = translate_path('special://home/addons/packages/')
home_addons_dir = translate_path('special://home/addons/')
destination_check = translate_path('special://home/addons/plugin.video.fenlight/')
changelog_location = translate_path('special://home/addons/plugin.video.fenlight/resources/text/changelog.txt')
downloads_icon = get_icon('downloads')
addon_dir = 'plugin.video.fenlight'
zipfile_name = 'plugin.video.fenlight-%s.zip'
timeout = 30
move_attempts, move_wait = 4, 1000
heading_str = 'Fen Light Updater'
error_str = 'Error'
notification_occuring_str = 'Fen Light+ Update Occuring'
notification_available_str = 'Fen Light+ Update Available'
notification_updating_str = 'Fen Light+ Performing Update'
notification_rollback_str = 'Fen Light+ Performing Rollback'
result_str = 'Installed Version: [B]%s[/B][CR]Online Version: [B]%s[/B][CR][CR] %s'
no_update_str = '[B]No Update Available[/B]'
update_available_str = '[B]An Update is Available[/B][CR]Perform Update?'
continue_confirm_str = 'Continue with Update After Viewing Changes?'
success_str = '[CR]Success.[CR]Fen Light+ updated to version [B]%s[/B]'
rollback_heading_str = 'Choose Rollback Version'
success_rollback_str = '[CR]Success.[CR]Fen Light+ rolled back to version [B]%s[/B]'
confirm_rollback_str = 'Are you sure?[CR]Version [B]%s[/B] will overwrite your current installed version.' \
						'[CR]Fen Light+ will set your update action to [B]OFF[/B] if rollback is successful'
no_rollback_str = 'No previous versions found.[CR]Please install rollback manually'
error_update_str = 'Error Updating.[CR]%s[CR][CR]%s'
unchanged_str = 'Your current version was not changed.'
changed_str = 'Fen Light+ may need reinstalling. Please install the update manually.'
reason_download_str = 'Could not download the update (%s). Check your connection and try again.'
reason_damaged_str = 'The downloaded update was incomplete or damaged. Please try again.'
reason_unpack_str = 'The downloaded update could not be unpacked. Please try again.'
reason_in_use_str = 'Something has the Fen Light+ folder open (often a File Explorer window). Close it and try again.'
reason_install_str = 'The update could not be installed (%s).'
reason_restore_str = 'The update failed and the old version could not be restored.'
error_rollback_str = 'Error rolling back.[CR]Please install rollback manually'
changes_heading_str = 'New Online Release (v.%s) Changelog'
view_changes_str = 'Do you want to view the changelog for the new release before installing?'
no_changes_str = 'You are running the current version of Fen Light+.[CR][CR]There is no new version changelog to view.'

def move_folder(source, destination):
	for attempt in range(1, move_attempts + 1):
		try: return os.rename(source, destination)
		except PermissionError:
			if attempt == move_attempts: raise
			sleep(move_wait)

class UpdateError(Exception):
	def __init__(self, reason, detail='', changed=False):
		Exception.__init__(self, detail or reason)
		self.reason, self.changed = reason, changed

def swap_reason(error):
	if isinstance(error, PermissionError) or getattr(error, 'winerror', None) in (5, 32): return reason_in_use_str
	return reason_install_str % error.__class__.__name__

def install_zip(zip_location):
	# The installed add-on is only touched once update is downloaded and valid
	installed = osPath.join(home_addons_dir, addon_dir)
	staging, backup = osPath.join(packages_dir, 'fenlight_update_staging'), osPath.join(packages_dir, 'fenlight_update_backup')
	if osPath.isdir(backup) and not osPath.isdir(installed):
		try: move_folder(backup, installed)
		except Exception as e: raise UpdateError(reason_restore_str, 'could not restore the add-on from %s: %r' % (backup, e), changed=True)
	for folder in (staging, backup): shutil.rmtree(folder, ignore_errors=True)
	try:
		with ZipFile(zip_location) as zip_file:
			bad_file = zip_file.testzip()
			if bad_file is not None: raise UpdateError(reason_damaged_str, 'zip failed its check at %s' % bad_file)
			if not any(i.startswith(addon_dir + '/') for i in zip_file.namelist()): raise UpdateError(reason_damaged_str, 'zip has no %s/ folder' % addon_dir)
	except UpdateError: raise
	except Exception as e: raise UpdateError(reason_damaged_str, 'could not read the zip: %r' % e)
	if not unzip(zip_location, staging, osPath.join(staging, addon_dir, ''), show_busy=False):
		shutil.rmtree(staging, ignore_errors=True)
		raise UpdateError(reason_unpack_str, 'could not unpack the zip into %s' % staging)
	try: move_folder(installed, backup)
	except Exception as e:
		shutil.rmtree(staging, ignore_errors=True)
		raise UpdateError(swap_reason(e), 'could not move %s aside: %r' % (installed, e))
	try: move_folder(osPath.join(staging, addon_dir), installed)
	except Exception as e:
		try: move_folder(backup, installed)
		except Exception as restore_error: raise UpdateError(reason_restore_str, 'new version could not be moved in (%r) and the old one could not be put back from %s (%r)' % (e, backup, restore_error), changed=True)
		shutil.rmtree(staging, ignore_errors=True)
		raise UpdateError(swap_reason(e), 'could not move the new version into %s: %r' % (installed, e))
	for folder in (staging, backup): shutil.rmtree(folder, ignore_errors=True)

def get_location(insert=''):
	return 'https://github.com/%s/%s/raw/main/packages/%s' % (get_setting('fenlight.update.username'), get_setting('update.location'), insert)

def get_versions():
	try:
		result = requests.get(get_location('fen_light_version'), timeout=timeout)
		if result.status_code != 200:
			logger('Fen Light Updater', 'Version check returned HTTP %s' % result.status_code)
			return None, None
		online_version = result.text.replace('\n', '')
		current_version = addon_version()
		return current_version, online_version
	except Exception as e:
		logger('Fen Light Updater', 'Version check failed: %r' % e)
		return None, None

def get_changes(online_version=None):
	try:
		if not online_version:
			current_version, online_version = get_versions()
			if not version_check(current_version, online_version): return ok_dialog(heading=heading_str, text=no_changes_str)
		show_busy_dialog()
		result = requests.get(get_location('fen_light_changes'), timeout=timeout)
		hide_busy_dialog()
		if result.status_code != 200: return notification(error_str, icon=downloads_icon)
		changes = result.text
		return show_text(changes_heading_str % online_version, text=changes, font_size='large')
	except:
		hide_busy_dialog()
		return notification(error_str, icon=downloads_icon)

def version_check(current_version, online_version):
	return string_alphanum_to_num(current_version) != string_alphanum_to_num(online_version)

def update_check(action=4):
	if action == 3: return
	current_version, online_version = get_versions()
	if not current_version: return
	if not version_check(current_version, online_version):
		if action == 4: return ok_dialog(heading=heading_str, text=result_str % (current_version, online_version, no_update_str))
		return
	if action in (0, 4):
		if not confirm_dialog(heading=heading_str, text=result_str % (current_version, online_version, update_available_str), ok_label='Yes', cancel_label='No'): return
		if confirm_dialog(heading=heading_str, text=view_changes_str, ok_label='Yes', cancel_label='No'):
			get_changes(online_version)
			if not confirm_dialog(heading=heading_str, text=continue_confirm_str, ok_label='Yes', cancel_label='No'): return
	if action == 1: notification(notification_occuring_str, icon=downloads_icon)
	elif action == 2: return notification(notification_available_str, icon=downloads_icon)
	return update_addon(online_version, action)

def rollback_check():
	current_version = get_versions()[0]
	url = 'https://api.github.com/repos/%s/%s/contents/packages' % (get_setting('fenlight.update.username'), get_setting('update.location'))
	show_busy_dialog()
	try: results = requests.get(url, timeout=timeout)
	except Exception as e:
		logger('Fen Light Updater', 'Rollback list failed: %r' % e)
		results = None
	hide_busy_dialog()
	if results is None or results.status_code != 200:
		if results is not None: logger('Fen Light Updater', 'Rollback list returned HTTP %s' % results.status_code)
		return ok_dialog(heading=heading_str, text=error_rollback_str)
	results = [i['name'].split('-')[1].replace('.zip', '') for i in results.json() if 'plugin.video.fenlight' in i['name'] \
#				and not i['name'].split('-')[1].replace('.zip', '') == current_version
	]
	if not results: return ok_dialog(heading=heading_str, text=no_rollback_str)
	results.sort(key=lambda v: [int(p) if p.isdigit() else 0 for p in v.split('.')], reverse=True)
	list_items = [{'line1': item, 'icon': downloads_icon} for item in results]
	kwargs = {'items': json.dumps(list_items), 'heading': rollback_heading_str}
	rollback_version = select_dialog(results, **kwargs)
	if rollback_version == None: return
	if not confirm_dialog(heading=heading_str, text=confirm_rollback_str % rollback_version): return
	update_addon(rollback_version, 5)

def update_addon(new_version, action):
	close_all_dialog()
	execute_builtin('ActivateWindow(Home)', True)
	notification_str = notification_rollback_str if action == 5 else notification_updating_str
	notification(notification_str, icon=downloads_icon)
	zip_name = zipfile_name % new_version
	url = get_location('%s') % zip_name
	show_busy_dialog()
	error = None
	try: result = requests.get(url, stream=True, timeout=timeout)
	except Exception as e: result, error = None, UpdateError(reason_download_str % 'could not connect', 'download request failed: %r' % e)
	hide_busy_dialog()
	if error is None and result.status_code != 200: error = UpdateError(reason_download_str % ('HTTP %s' % result.status_code), 'download of %s returned HTTP %s' % (url, result.status_code))
	zip_location = osPath.join(packages_dir, zip_name)
	if error is None:
		try:
			with open(zip_location, 'wb') as f: shutil.copyfileobj(result.raw, f)
		except Exception as e: error = UpdateError(reason_download_str % 'the download was interrupted', 'download failed part way: %r' % e)
	if error is None:
		try: install_zip(zip_location)
		except UpdateError as e: error = e
		except Exception as e: error = UpdateError(reason_install_str % e.__class__.__name__, 'install failed unexpectedly: %r' % e)
	try: delete_file(zip_location)
	except: pass
	if error:
		logger('Fen Light Updater', 'Update to %s failed: %s' % (new_version, error))
		return ok_dialog(heading=heading_str, text=error_update_str % (error.reason, changed_str if error.changed else unchanged_str))
	if action == 5:
		set_setting('update.action', '3')
		ok_dialog(heading=heading_str, text=success_rollback_str % new_version)
	elif action in (0, 4) and confirm_dialog(heading=heading_str, text=success_str % new_version, ok_label='Changelog', cancel_label='Exit', default_control=10) != False:
			show_text('Changelog', file=changelog_location, font_size='large')
	update_local_addons()
	disable_enable_addon()
