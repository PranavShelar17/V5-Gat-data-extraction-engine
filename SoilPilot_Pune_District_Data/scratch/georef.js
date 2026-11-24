//var serviceUrl = "http://10.248.222.135/gisindia/rest/services/lrd/MapServer/"; //"http://rsgis.nic.in/ArcGIS/rest/services/ddwsnew/MapServer/";
//var token = 'H1fUQ2DFWgMIBcHoUm6Frr4YIUO-Mb0hpvhFzUpFrkWcaEBvzx92-Jr3_7WDkp64'; //wgjoPlE2XYlRBxRnDrrPgoj_tAIlD_mEdg-KgvkHXnNeT9SLUoiBhkeLQIDIjcWR
//var token = 'gWBJYIcwoP5Es-zSlX9rNPoAqr-pmwdkxBjEYpRMwIgrTxVykuxvv68-FK9Uu5WD'; //AP http://10.160.4.135/
var serviceUrl = "../gisproxy/MapServer/"; //"http://rsgis.nic.in/ArcGIS/rest/services/ddwsnew/MapServer/";
var token = '-RA1jyuE1L1Wnjnbtawc2lVowifghsJexBXoYEgiel7Bl2ioB0eYN9yeNoFxGYpz'; //wgjoPlE2XYlRBxRnDrrPgoj_tAIlD_mEdg-KgvkHXnNeT9SLUoiBhkeLQIDIjcWR
var parameters = new URLSearchParams(window.location.search);
var giscode = null;
var plotid = parameters.get('plot');
var levelCount;
var plotLayer = null;
var selPlotLyr = null;
var nicMap = null;
var mapLevel = -1;  //0 - State, 1 - Districts, 2 - Subdistrict, 3 - Villages
var masterCode = '*'; // '' When state, state code when district and district code when village
var vilBoundLayer = null;
var themeLyr = null;
var overlayLyr = null;
//var loadData = false;
var levelChanged = false;
var codeChanged = false;
var popup = null;
var serverData = [];
var parser = new jsts.io.OL3Parser();
var esrijsonFormat = new ol.format.EsriJSON();
var map = null;
var epsg = '4326';
var newPage = '';

var sidebar;

var giscode; //var plotid;
var queryParams = null;

// var wmsSource = new ol.source.TileWMS({
//         url: 'https://bhuvan-ras2.nrsc.gov.in/tilecache/tilecache.py',
//            params: {'LAYERS': 'bhuvan_imagery',
//                transparent: true,
//                state: $('#level_0').val(),
//                SRS: "EPSG:" + epsg,
//                VERSION: '1.1.1',
//                SERVICE: 'WMS',
//                REQUEST:'GetMap',
//                FORMAT:'image/png'
//            },
//        attributions: [new ol.Attribution({
//                html: 'Source: Bhuvan  © <a href="https://bhuvan-app1.nrsc.gov.in" target="_blank">Bhuvan</a>'
//            })]
//    });
//    
//    var wmsLayer = new ol.layer.Tile({
//        source: wmsSource,
//        visible: true
//    });
//   
$(document).ready(function () {
    $('.mask').hide();
    $("#bt-info-close").button({
        icons: {
            primary: "ui-icon-close"
        },
        text: false
    }).click(function (event) {
        $('#plotInfoContPop').slideUp();
    });
    $('#plotInfoContPop').slideUp();

    stateComboLoader();

});


function stateComboLoader()
{
    $.post("../rest/Administration/ActiveStateList",
            {},
            function (data) {

                var ht = '<tr><td>State </td><td><select id="level_0" onchange="loadVillages();">';
                for (var i = 0; i < data.length; i++) {

                    ht += '<option value="' + data[i]["code"] + '">' + data[i]["value"] + "</option>";
                }
                ht += '</select></td></tr>';

                $('#location_table').append($(ht));

                loadVillages();
                
                map = new ol.Map({
        target: 'map',
        layers: [],
        view: new ol.View({
            center: ol.proj.transform([78.9629, 20.5937], 'EPSG:4326', 'EPSG:3857'),
            zoom: 4,
            minZoom: 0,
            maxZoom: 100
        })

    });

    sidebar = new ol.control.Sidebar({element: 'sidebar', position: 'left', rememberScroll: true});
    map.addControl(sidebar);
    if (screen.width >= 768) {
        sidebar.open('home-pane');
    } else {
        sidebar.close();
    }
            });
            
            
}
function loadVillages() {
    $("#location_table").find("tr:gt(0)").remove();

    $.post("../rest/Levels/count",
            {for : 'vsr',
                state: $('#level_0').val()},
            function (count) {
                levelCount = count;
                $.post("../rest/Levels/LevelLabels", {state: $('#level_0').val()}, function (data) {

                    for (var i = 0; i < count; i++) {
                        var ht = '<tr><td>' + data[i] + ' </td><td><select id="level_' + (i + 1) + '"';
                        if (i === count - 1) {
                            ht += ' onchange="loadMap();" ';
                        } else {
                            ht += ' onchange="fetchLevels(' + (i + 1) + ');" ';
                        }
                        ht += '></select></td></tr>';
                        $('#location_table').append($(ht));

                    }

                    fetchLevels(0);
                });
                $("#level_" + 4).append("<option value='' selected='selected'>--Select--</option>");
            });
}
function doSelectPlot(data) {
    if (data.giscode === '' || data.plotid === '') {
        return;
    }
    if (selPlotLyr !== null)
        selPlotLyr.setVisible(false);
    if (selPlotLyr === null) {
        selPlotLyr = new ol.layer.Image({
            source: new ol.source.ImageWMS({
                url: '../WMS',
                params: {'LAYERS': 'PLOT_LIST',
                    state: $('#level_0').val(),
                    giscode: data.giscode,
                    plot_id: data.plotid,
                    'STYLES': 'PLOT_SELECTION',
                    srs: 'EPSG:4326',
                    VERSION: '1.1.1',
                },
                serverType: 'geoserver',
                visible: false
            }),
            // maxResolution: 0.00004291534423828125
        });

        selPlotLyr.getSource().on('imageloadend', function () {
            selPlotLyr.setVisible(true);

        });
        selPlotLyr.getSource().on('change', function () {
            if (selPlotLyr.getSource().getState() === "ready") {
                selPlotLyr.setVisible(true);
            }
        });

        map.addLayer(selPlotLyr);
        selPlotLyr.setVisible(true);
    } else {
        selPlotLyr.getSource().updateParams(
                {state: $('#level_0').val(),
                    giscode: data.gis_code,
                    plot_id: data.plotid});
        selPlotLyr.setVisible(true);
    }

   var extent = [data.xmin, data.ymin, data.xmax, data.ymax];
      console.log(extent);
    map.getView().fit(extent, map.getSize());
}

function loadMap() {
    $('#plotinfo').html('');
    $('#surveyNo').val('');
    if (selPlotLyr != null) selPlotLyr.setVisible(false);
    if (plotLayer != null) plotLayer.setVisible(false);
    $("#surveyNo").val();
    
    if ($('#level_4').val() === '') {
        if (selPlotLyr != null) selPlotLyr.setVisible(false);
        if (plotLayer != null) plotLayer.setVisible(false);
        $('#plotinfo').html('');
        $('#surveyNo').val('');
    }
    
let gisCode = selectedLevels1();
        $.post("../rest/MapInfo/getVVVVExtentGeoref",
        {
        state: $('#level_0').val(),
                giscode: gisCode,
                srs: epsg
        },
                function (data) {

                gisCode = data.gisCode;
                        $('#attribution').html(data.attribution);
                        if (data.xmax || data.ymax) {

                if (plotLayer === null) {
                plotLayer = new ol.layer.Image({
                source: new ol.source.ImageWMS({
                url: '../WMS',
                        params: {'LAYERS': 'VILLAGE_MAP',
                                transparent: true,
                                state: $('#level_0').val(),
                                gis_code: gisCode,
                                srs: 'EPSG:4326',
                                overlay_codes: '',
                                "CRS": "",
                                'STYLES': "VILLAGE_MAP",
                        },
                        serverType: 'geoserver'
                })
                });
                        //plotLyr.setVisible(true);

                plotLayer.getSource().on('imageloadend', function () {
                plotLayer.setVisible(true);
                });
               plotLayer.getSource().on('change', function () {
                if (plotLayer.getSource().getState() === "ready") {
                plotLayer.setVisible(true);
                }
                });
                        map.addLayer(plotLayer);
                } else {
                plotLayer.getSource().updateParams(
                {state: $('#level_0').val(),
                        gis_code: gisCode,
                        overlay_codes: '',
                        "CRS": ""});
                        //plotLyr.setVisible(true);
                }

                map.getView().fit([data.xmin, data.ymin, data.xmax, data.ymax], map.getSize());
                plotListofVillage(gisCode);
                } else {

                if (plotLayer) {
                plotLayer.setVisible(false);
                }
                if (selPlotLyr) {
                selPlotLyr.setVisible(false);
                }

                }
            });
      
}


function selectedLevels() {
    var sels = "";
    for (var i = 1; i <= levelCount; i++) {
        sels = sels + $("#level_" + i).val() + ",";
    }

    if ($("#level_1").val() === 'R') {
        sels = sels + "VM";
    } else if (($("#level_1").val() === 'U')) {
        sels = sels + "CM";
    }
    return sels;
}
function selectedLevels1() {
    var sels1 = "";
    //alert("levelCount"+levelCount);
    for (var i = 1; i <= 4; i++) {
        sels1 = sels1 + $("#level_" + i).val();
        if (i === 1)
        {
            if (sels1 === 'R') {
                sels1 = sels1 + "VM";
            } else {
                sels1 = sels1 + "CM";
            }
        }
    }
    return sels1;
}

function nl2br(str, is_xhtml) {
    var breakTag = (is_xhtml || typeof is_xhtml === 'undefined') ? '<br />' : '<br>';
    return (str + '').replace(/([^>\r\n]?)(\r\n|\n\r|\r|\n)/g, '$1' + breakTag + '$2');
}

function login() {
    newPage = 'login';
    var form = $('<form action="../login.jsp" method="post">' +
            '<input type="hidden" name="state" value="' + $('#level_0').val() + '" />' +
            '</form>');
    $('body').append(form);
    $(form).submit();
}

function selectPlot1(plotNo) {
    $("#load").fadeIn(250);
    $('.mask').show();
    $("#surveyNo").val(plotNo);
    $.post("../rest/MapInfo/getPlotInfo", {
        state: $('#level_0').val(),
        giscode: selectedLevels1(),
        plotno: plotNo,
        srs: epsg
    },
            function (data) {
                console.log("data " + data);
                $.post("../rest/MapInfo/getExtentGeoref",
                        {
                            state: $('#level_0').val(),
                            giscode: selectedLevels1(),
                            plotid: data.plotid,
                            srs: epsg
                        }, function (data1) {
                    console.log("data1 " + data1);
                    doSelectPlot(data1);
                  //  var info = "<button type='button' onclick='bufferDistPopup()'>Buffer</button><br /><br />"
                    var info = "<span";

                    info += nl2br(">" + data.info);
                    if (data.infoLinks !== null) {
                        if (data.infoLinks.indexOf("signplotreport.jsp") > 0) {
                            data.infoLinks = data.infoLinks.replace("signplotreport", "signplotreportpublic");
                        }
                        info += "" + data.infoLinks;
                    }
                    info += '</span><br />';
                    $('#plotinfo').html(info);
                    $("#load").fadeOut(250);
                    $('.mask').hide();
                    if (screen.width <= 768) {
                        $('#plotInfoPop').html(info);
                        $('#plotInfoContPop').slideDown();

                    }
                });
            }


    );

    /*  $('#plotinfo').html('<i class="fa fa-spinner fa-spin" style="font-size:24px"></i>');
     $('#plotInfoPop').html('<i class="fa fa-spinner fa-spin" style="font-size:24px"></i>');
     if (selPlotLyr !== null) {
     selPlotLyr.setVisible(false);
     }
     
     let theGisCode = selectedLevels1();
     console.log(theGisCode);
     $.ajax({url: "../rest/MapInfo/getVVVVExtentGeoref", async: false, type: "POST", data:
     {
     state: $('#level_0').val(),
     giscode: theGisCode,
     plotno: plotNo,
     srs: epsg
     }, success: function (data) {
     console.log(data);
     //  $('#plotInfoPop').html(nl2br(data.info));
     //  $('#plotInfoContPop').slideDown();
     doSelectPlot(data);
     }}); */

}



function fetchLevels(level, selection) {
    if (level >= levelCount)
        return;

    var sels = "";
    for (var i = 1; i <= level; i++) {
        sels = sels + $("#level_" + i).val() + ",";
    }

    $.ajax({url: "../rest/VillageMapService/ListsAfterLevelGeoref", async: false, type: "POST", data:
                {state: $('#level_0').val(),
                    level: level,
                    codes: sels,
                    hasmap: true},
        success: function (data) {
            console.log(data);

            for (var l = 0; l < data.length; l++) {
                $("#level_" + (level + l + 1) + " option").remove();
                for (var i = 0; i < data[l].length; i++) {

                    if (data[l][i].extraParms.hasData && data[l][i].extraParms.hasData === true) {
                        var vl = "";
                        if (data[l][i].toStringIsCode === true) {
                            vl = data[l][i].code;
                        } else if (data[l][i].toStringIsValue === true) {
                            vl = data[l][i].value;
                        } else {
                            vl = data[l][i].code + " " + data[l][i].value;
                        }
                        $("#level_" + (level + l + 1) + "")
                                .append($("<option></option>")
                                        .attr("value", data[l][i].code)
                                        .text(vl));

                    }

                }
            }
            if (selection) {
                $("select option[value='" + selection + "']").attr("selected", "selected");
            }
            if (data[0].length === 1 && data[0][0].code === "_") {
                $('#level_tr_' + (level + 1)).hide();
            } else {
                $('#level_tr_' + (level + 1)).show();
            }
            //if (level < levelCount - 1) {
            //fetchLevels(level + 1);
            //} else {
            if (queryParams)
                return;
            queryParams = window.location.search;
            var l = queryParams.split("=");

            if (l[1]) {
                $("#level_1").val(l[1].slice(0, l[1].search("&")));
                $("#level_1").change();
                $("#level_2").val(l[2].slice(0, l[2].search("&")));
                $("#level_2").change();
                $("#level_3").val(l[3].slice(0, l[3].search("&")));
                $("#level_3").change();
                $("#level_4").val(l[4].slice(0, l[4].search("&")));
                plotid = l[5].slice(0, l[5].search("&"));
                giscode = l[6];
            }

            if ($("#level_1").val() === null || $("#level_2").val() === null || $("#level_3").val() === null || $("#level_4").val() === null) {
                alert("this map is not geo referenced");
                var loc = window.location.href;

                window.location.assign(loc.split("?")[0]);
                return;
            }
            $("#level_" + 4).prepend("<option value='' selected='selected'>--Select--</option>");
            if (selPlotLyr !== null) selPlotLyr.setVisible(false);
            if (plotLayer !== null) plotLayer.setVisible(false);
            $('#plotinfo').html('');
            $('#surveyNo').val('');
            $("#surveyNumber").empty();

        }, dataType: 'json'});
}

function plotListofVillage(gisCode) {
    $.ajax({
        url: "../rest/VillageMapService/kidelistFromGisCodeMH",
        type: "POST",
        async: false,
        data: {
            state: '27',
            logedLevels: gisCode
        },
        success: function (response) {
            $("#surveyNumber").empty();
            var toAppend = ''
            for (var i in response) {
                toAppend += '<option value="' + response[i] + '">' + response[i] + '</option>>'
            }
            $("#surveyNumber").append('<option value="----Select----">----Select----</option>>'+toAppend);
        },
        error: function () {

        }
    }
    , 'json');
}