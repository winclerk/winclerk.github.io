<?php
/**
 * Winchester news sign-in (paste into Code Snippets as a PHP snippet, "Run snippet everywhere").
 *
 * The portal sync posts Town news to this site with a WordPress Application Password.
 * The web host drops the normal "Authorization" header before WordPress sees it, so
 * the sync also sends the same sign-in in an "X-WP-Basic" header. This hands it to
 * WordPress, which then checks the Application Password exactly as usual: a wrong
 * or revoked password is still refused. It only acts on REST API requests
 * (/wp-json/), only when no sign-in already arrived, and changes nothing else.
 *
 * In Code Snippets, leave out the "<?php" line above.
 * Source: wordpress/news-signin-snippet.php in winclerk/winclerk.github.io.
 */
if ( empty( $_SERVER['PHP_AUTH_USER'] ) && false !== strpos( (string) ( $_SERVER['REQUEST_URI'] ?? '' ), '/wp-json/' ) ) {
	$wch_auth = '';
	foreach ( array( 'HTTP_AUTHORIZATION', 'REDIRECT_HTTP_AUTHORIZATION', 'HTTP_X_WP_BASIC' ) as $wch_key ) {
		if ( ! empty( $_SERVER[ $wch_key ] ) ) {
			$wch_auth = (string) $_SERVER[ $wch_key ];
			break;
		}
	}
	if ( 0 === stripos( $wch_auth, 'basic ' ) ) {
		$wch_pair = base64_decode( substr( $wch_auth, 6 ), true );
		if ( is_string( $wch_pair ) && false !== strpos( $wch_pair, ':' ) ) {
			list( $_SERVER['PHP_AUTH_USER'], $_SERVER['PHP_AUTH_PW'] ) = explode( ':', $wch_pair, 2 );
		}
	}
	unset( $wch_auth, $wch_key, $wch_pair );
}
