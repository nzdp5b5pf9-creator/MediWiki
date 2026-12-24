-- Version 3 : seuls les articles validés comptent. Des autres, il ne reste que
-- de quoi les reconnaître, pour ne pas les redemander à Wikipédia.
DELETE FROM image WHERE page_id IN (SELECT page_id FROM article WHERE statut IN('a_revoir','rejete'));
DELETE FROM extrait WHERE page_id IN (SELECT page_id FROM article WHERE statut IN('a_revoir','rejete'));
DELETE FROM article_specialite WHERE page_id IN (SELECT page_id FROM article WHERE statut IN('a_revoir','rejete'));
