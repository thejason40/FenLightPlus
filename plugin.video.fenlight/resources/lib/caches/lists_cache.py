# -*- coding: utf-8 -*-
from caches.base_cache import BaseCache, get_timestamp
# from modules.kodi_utils import logger

GET_ALL = 'SELECT id FROM lists'
DELETE_ALL = 'DELETE FROM lists'
CLEAN = 'DELETE from lists WHERE CAST(expires AS INT) <= ?'

class ListsCache(BaseCache):
	def __init__(self):
		BaseCache.__init__(self, 'lists_db', 'lists')

	def delete_all_lists(self):
		try:
			dbcon = self.manual_connect('lists_db')
			for i in dbcon.execute(GET_ALL): self.delete_memory_cache(str(i[0]))
			dbcon.execute(DELETE_ALL)
			dbcon.execute('VACUUM')
			return True
		except: return False

	def clean_database(self):
		try:
			dbcon = self.manual_connect('lists_db')
			dbcon.execute(CLEAN, (get_timestamp(),))
			dbcon.execute('VACUUM')
			return True
		except: return False
	
	def delete_tmdb_list(self, list_id):
		try:
			# Delete cache for all pages of this list
			dbcon = self.manual_connect('lists_db')
			search_pattern = f'tmdb_list_{list_id}_%'
			# Find and delete from memory cache first
			for i in dbcon.execute("SELECT id FROM lists WHERE id LIKE ?", (search_pattern,)):
				self.delete_memory_cache(str(i[0]))
			# Delete from database
			dbcon.execute("DELETE FROM lists WHERE id LIKE ?", (search_pattern,))
			return True
		except:
			return False

lists_cache = ListsCache()

def lists_cache_object(function, string, args, json=False, expiration=48):
	cache = lists_cache.get(string)
	if cache is not None: return cache
	if isinstance(args, list): args = tuple(args)
	else: args = (args,)
	if json:
		response = function(*args)
		if response is None or response.status_code != 200: return None
		result = response.json()
	else: result = function(*args)
	if result is not None: lists_cache.set(string, result, expiration=expiration)
	return result
	
