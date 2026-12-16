SELECT l.domain,c.raw_base_url,c.raw_callback_url
FROM leads l
JOIN contracted_merchants c ON c.normalized_domain=l.contract_match_domain
WHERE l.do_not_contact
ORDER BY random()
LIMIT 30;

SELECT reverse(split_part(reverse(domain),'.',1)) AS tld,count(*)
FROM leads
WHERE do_not_contact
GROUP BY 1
ORDER BY 2 DESC
LIMIT 15;
