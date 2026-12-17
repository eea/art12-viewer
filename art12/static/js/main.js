// The title attributes are text (database values), shown as HTML by PowerTip:
// escaped, only the formatting tags used in the column headers are kept.
var safeTooltip = function (text) {
    var escaped = $('<div>').text(text).html();
    return escaped.replace(/&lt;(\/?)(br|sup|sub|b|i|em|strong)\s*\/?&gt;/gi, '<$1$2>');
};

// jQuery Power Tip
var showTooltip = function (cell, html, place, smart, mouseOnToPopup) {
    cell.data('powertip', html);
    cell.powerTip({
        placement: place,
        smartPlacement: smart,
        mouseOnToPopup: mouseOnToPopup,
        offset: 0,
    });
};

$(document).ready(function () {
    $(".complex_datatable td, .complex_datatable th").each(function () {
        var cell = $(this);
        var place = cell.data('tooltip-place') || "sw-alt";
        var title = cell.attr('title');

        if (cell.data('tooltip') === 'html') {
            showTooltip(cell, cell.find('.tooltip-html').html(), place, false, true);
            return;
        }
        if (title) {
            var mouseover = cell.data('tooltip') === 'mouseover';
            showTooltip(cell, safeTooltip(title).replaceAll('\n', '<br />'), place, true, mouseover);
            cell.removeAttr('title');
        } else if (cell.data('tooltip') === 'mouseover') {
            cell.removeAttr('title');
        }
    });
});

// Replaces the options of a select box with [value, label] pairs, keeping the
// selected value when it is still one of them.
var fillSelect = function (select, options, selected) {
    select.empty();
    $.each(options, function (index, element) {
        var option = $('<option></option>').text(element[1]).val(element[0]);
        if (element[0] == selected) {
            option.prop('selected', true);
        }
        select.append(option);
    });
};

var loadOptions = function (url, params, select, selected) {
    $.ajax({
        type: 'GET',
        url: url,
        data: params,
        dataType: 'json',
        success: function (options) {
            fillSelect(select, options, selected);
        },
        error: function () {
            alert('Error on selection');
        }
    });
};

$(document).ready(function () {
    $('#period').on('change', function () {
        var period = $(this).find(':selected').val();
        var subject = $('#subject');
        var country = $('#country');
        if (subject.length) {
            loadOptions($(this).data('href'), {'dataset_id': period}, subject,
                        subject.find(':selected').val());
        }
        if (country.length) {
            loadOptions($(this).data('href-countries'), {'dataset_id': period}, country,
                        country.find(':selected').val());
        }
    });

    $('#subject').on('change', function () {
        var reportedName = $('#reported_name');
        var params = {
            'dataset_id': $('#period').find(':selected').val(),
            'subject': $(this).find(':selected').val()
        };
        loadOptions($(this).data('href'), params, reportedName,
                    reportedName.find(':selected').val());
    });

    var copy_alert = 'Copying the data is not allowed';
    $('.copy-disabled').on('contextmenu', function(e){
        alert(copy_alert);
        return false;
    });

    var ctrlDown = false;
    var ctrlKey = 17, aKey=65, cKey = 67;

    $(document).keydown(function(e){
        if (e.keyCode == ctrlKey) ctrlDown = true;
    }).keyup(function(e){
        if (e.keyCode == ctrlKey) ctrlDown = false;
    });

    $('.copy-disabled').on('keydown', (function(e) {
        if (ctrlDown && (e.keyCode == cKey || e.keyCode == aKey)){
            alert(copy_alert);
            return false;
        }
    }));
});


// Flash Messages
$(document).ready( function () {

    var msg = $('.flashmessage');

    var show_flash = function () {
        $(msg).addClass('show');
    }

    var hide_flash = function () {
        $(msg).removeClass('show');
    }

    window.setTimeout(show_flash, 600);
    window.setTimeout(hide_flash, 3600);

    $(msg).on('mouseenter', show_flash);

    $(msg).on('mouseleave', function () {
        window.setTimeout(hide_flash, 600);
    });
});

$(function() {
    $('.close-popup').on('click', function (evt) {
      evt.preventDefault();
      window.close();
    });

    $('body').on('click', '.popup-btn', function(evt) {
      evt.preventDefault();
      var link = $(this);
      var url = link.attr('href');
      var name = "Comments";
      var params = 'height=600,width=600,screenX=300,screenY=100,scrollbars=1';
      var popup = window.open(url, name, params);
      popup.focus();
    });


    $('body').on('click', '.js-show-eu-map', function (evt) {
        var url = $(this).data('url');
        if (url != "") {
            var title = "EU map of population trend";
            var params = "left=400,top=100,width=510,height=880," +
                "toolbar=0,resizable=0,scrollbars=0";
            window.open(url, title, params).focus();
        }
    });

    $('body').on('click', '.js-wiki-popup', function (evt) {
        evt.preventDefault();
        var params = 'height=600,width=600,screenX=300,screenY=100,scrollbars=1';
        window.open($(this).data('url'), '', params).focus();
    });

    $('body').on('click', '.js-show-map', function(evt) {
        var url = $(this).data('url');
        if (url != "") {
            var title = "Map";
            var params = "left=400,top=100,width=1000,height=600," +
                            "toolbar=0,resizable=0,scrollbars=0";
            window.open(url, title, params).focus();
        }
    });
});


// The filter forms (summary, progress, report): searchable select boxes
$(document).ready(function () {
    if (!$.fn.select2) {
        return;
    }
    var select2Boxes = {
        '.select2-period': 'Search period...',
        '.select2-subject': 'Search subject...',
        '.select2-reported-name': 'Search reported name...',
        '.select2-conclusion': 'Search conclusion...',
        '.select2-country': 'Search country...'
    };
    $.each(select2Boxes, function (selector, placeholder) {
        $(selector).select2({
            placeholder: placeholder,
            allowClear: true,
            width: '100%'
        });
    });
});

// Links that change something (ex: log out) are sent as a POST with the CSRF
// token, only to this site.
var isSameOrigin = function (url) {
    var link = document.createElement('a');
    link.href = url;
    return link.origin === window.location.origin;
};

var postTo = function (url) {
    if (!isSameOrigin(url)) {
        return;
    }
    var form = $('<form method="post"></form>').attr('action', url);
    $('<input type="hidden" name="csrf_token">')
        .val($('meta[name="csrf-token"]').attr('content'))
        .appendTo(form);
    form.appendTo('body').trigger('submit');
};

// replaces the inline onclick handler (Content-Security-Policy)
$(document).ready(function () {
    $('body').on('click', '.post-link', function (evt) {
        evt.preventDefault();
        postTo($(this).attr('href'));
    });

    $('body').on('click', '.js-close-modal', function (evt) {
        evt.preventDefault();
        $('.modal-bg').addClass('hidden');
    });
});
