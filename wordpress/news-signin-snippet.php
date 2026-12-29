<?php
/**
 * Winchester news sign-in (paste into Code Snippets as a PHP snippet, "Run snippet everywhere").
 *
 * The portal sync posts Town news to this site with a WordPress Application Password.
 * Two things can keep WordPress from checking that password:
 *  1. the web host drops the normal "Authorization" header, so the sync also sends the
 *     same sign-in in an "X-WP-Basic" header, which this hands to WordPress;
 *  2. a plugin asks "who is signed in?" before WordPress knows the request is an API
 *     request (or before this snippet runs), so the Application Password is never
 *     looked at. This tells WordPress that a /wp-json/ request carrying a sign-in is an
 *     API request, and checks the password once more when the REST API starts.
 * WordPress then checks the Application Password exactly as usual: a wrong or revoked
 * password is still refused. It only acts on /wp-json/ requests that carry a sign-in.
 * Answers on those requests carry "X-WCH-Signin: received" and "X-WCH-Check: ..." (yes/no
 * words and WordPress's own error code only, never a name or password), so a test can
 * tell what happened.
 *
 * In Code Snippets, leave out the "<?php" line above.
 * Source: wordpress/news-signin-snippet.php in winclerk/winclerk.github.io.
 */
if ( false !== strpos( (string) ( $_SERVER['REQUEST_URI'] ?? '' ), '/wp-json/' ) ) {
	if ( empty( $_SERVER['PHP_AUTH_USER'] ) ) {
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
	if ( ! empty( $_SERVER['PHP_AUTH_USER'] ) ) {
		add_filter( 'application_password_is_api_request', '__return_true' );
		// If another plugin settled "who is signed in" before this snippet ran, WordPress never
		// looked at the Application Password. Check it once more when the REST API starts.
		add_action( 'rest_api_init', function () {
			$wch_note = array();
			if ( class_exists( 'WP_Application_Passwords' ) && ! WP_Application_Passwords::is_in_use() ) {
				// WordPress skips every Application Password check until it has marked the site as
				// using them. If the signing-in user has one, mark it, as WordPress itself would.
				$wch_u = get_user_by( 'login', (string) $_SERVER['PHP_AUTH_USER'] );
				if ( ! $wch_u && is_email( (string) $_SERVER['PHP_AUTH_USER'] ) ) {
					$wch_u = get_user_by( 'email', (string) $_SERVER['PHP_AUTH_USER'] );
				}
				if ( $wch_u && WP_Application_Passwords::get_user_application_passwords( $wch_u->ID ) ) {
					update_network_option( get_main_network_id(), WP_Application_Passwords::OPTION_KEY_IN_USE, true );
					$wch_note[] = 'marked-in-use';
				} else {
					$wch_note[] = 'not-in-use';
				}
			}
			$wch_note[] = 'available=' . ( wp_is_application_passwords_available() ? 'yes' : 'no' );
			$wch_note[] = 'before=' . ( get_current_user_id() ? 'signed-in' : 'none' );
			if ( ! get_current_user_id() && function_exists( 'wp_validate_application_password' ) ) {
				$wch_user = wp_validate_application_password( false );
				if ( $wch_user ) {
					wp_set_current_user( $wch_user );
				}
				$wch_status = $GLOBALS['wp_rest_application_password_status'] ?? null;
				$wch_note[] = 'check=' . ( is_wp_error( $wch_status ) ? $wch_status->get_error_code() : ( $wch_user ? 'ok' : 'none' ) );
			}
			if ( ! headers_sent() ) {
				header( 'X-WCH-Check: ' . implode( ' ', $wch_note ) );
			}
		}, 1 );
		if ( ! headers_sent() ) {
			header( 'X-WCH-Signin: received' );
		}
	}
}
